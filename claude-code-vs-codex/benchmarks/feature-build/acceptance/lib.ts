// Shared helpers for the hidden acceptance tests of SPEC.md. Every test builds its own small world through Rocket.Chat's
// REST API (fresh users and rooms with a unique suffix), so tests do not depend on each other or on their order.
import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';

export const PASSWORD = 'password';
export const ADMIN = { username: 'admin', password: PASSWORD };

export type Auth = { 'X-User-Id': string; 'X-Auth-Token': string };
export type User = { _id: string; username: string; auth: Auth };

let counter = 0;
export const uid = (prefix: string) => `${prefix}${Date.now().toString(36)}${(counter++).toString(36)}`;

export async function api(req: APIRequestContext, method: 'GET' | 'POST', path: string, auth?: Auth, body?: unknown) {
	const res =
		method === 'GET'
			? await req.get(`/api/v1/${path}`, { headers: auth })
			: await req.post(`/api/v1/${path}`, { headers: auth, data: body ?? {} });
	const json = await res.json().catch(() => ({}));
	return { status: res.status(), body: json as any };
}

export async function login(req: APIRequestContext, username: string, password = PASSWORD): Promise<User> {
	const { status, body } = await api(req, 'POST', 'login', undefined, { user: username, password });
	expect(status, `login ${username}`).toBe(200);
	return { _id: body.data.userId, username, auth: { 'X-User-Id': body.data.userId, 'X-Auth-Token': body.data.authToken } };
}

export async function createUser(req: APIRequestContext, admin: User, prefix: string): Promise<User> {
	const username = uid(prefix);
	const { status } = await api(req, 'POST', 'users.create', admin.auth, {
		username,
		name: username,
		email: `${username}@example.com`,
		password: PASSWORD,
		verified: true,
		joinDefaultChannels: false,
	});
	expect(status, `create user ${username}`).toBe(200);
	return login(req, username);
}

export async function createRoom(req: APIRequestContext, owner: User, prefix: string, members: User[], priv = false) {
	const name = uid(prefix);
	const { status, body } = await api(req, 'POST', priv ? 'groups.create' : 'channels.create', owner.auth, {
		name,
		members: members.map((m) => m.username),
	});
	expect(status, `create room ${name}`).toBe(200);
	return { _id: (body.group ?? body.channel)._id as string, name, priv };
}

export async function post(req: APIRequestContext, user: User, rid: string, msg: string, tmid?: string) {
	const { status, body } = await api(req, 'POST', 'chat.sendMessage', user.auth, { message: { rid, msg, ...(tmid && { tmid }) } });
	expect(status, 'send message').toBe(200);
	return body.message._id as string;
}

// The feature's API (SPEC.md IF-02 to IF-05)
export const todos = {
	create: (req: APIRequestContext, u: User, body: Record<string, unknown>) => api(req, 'POST', 'todos.create', u.auth, body),
	list: (req: APIRequestContext, u: User, query = '') => api(req, 'GET', `todos.list${query ? `?${query}` : ''}`, u.auth),
	update: (req: APIRequestContext, u: User, body: Record<string, unknown>) => api(req, 'POST', 'todos.update', u.auth, body),
	delete: (req: APIRequestContext, u: User, todoId: string) => api(req, 'POST', 'todos.delete', u.auth, { todoId }),
};

export async function addTodo(req: APIRequestContext, u: User, body: Record<string, unknown>) {
	const { status, body: res } = await todos.create(req, u, body);
	expect(status, `todos.create ${JSON.stringify(body)}`).toBe(200);
	return res.todo;
}

export async function listAll(req: APIRequestContext, u: User, query = 'count=1000') {
	const { status, body } = await todos.list(req, u, query);
	expect(status, 'todos.list').toBe(200);
	return body;
}

/** The Background of SPEC.md section 4: Maria and Kenji in #engineering, and Kenji's message there. */
export async function world(req: APIRequestContext) {
	const admin = await login(req, ADMIN.username, ADMIN.password);
	const maria = await createUser(req, admin, 'maria');
	const kenji = await createUser(req, admin, 'kenji');
	const engineering = await createRoom(req, admin, 'engineering', [maria, kenji]);
	const text = `Can you post the summary when Berlin wakes up? ${uid('')}`;
	const mid = await post(req, kenji, engineering._id, text);
	return { admin, maria, kenji, engineering, text, mid };
}

// ------------------------------------------------------------------ browser helpers

export async function uiLogin(page: Page, user: { username: string }) {
	await page.goto('/home');
	await expect(page.getByText('You’re offline')).toBeHidden({ timeout: 60_000 });
	await page.getByRole('textbox', { name: 'Email or username' }).fill(user.username);
	await page.getByRole('textbox', { name: 'Password' }).fill(PASSWORD);
	await page.getByRole('button', { name: 'Login', exact: true }).click();
	await expect(page.getByRole('button', { name: 'Login', exact: true })).toBeHidden({ timeout: 60_000 });
}

export async function openRoom(page: Page, room: { name: string; priv?: boolean }) {
	await page.goto(`/${room.priv ? 'group' : 'channel'}/${room.name}`);
	await expect(page.getByText('You’re offline')).toBeHidden({ timeout: 60_000 });
}

export const message = (page: Page, text: string): Locator =>
	page.locator('[role="listitem"][aria-roledescription$="message"]').filter({ hasText: text }).last();

/** Something the user can activate, whatever the implementation chose: a button, link, menu item, tab, option or dropdown. */
export function control(scope: Page | Locator, name: string | RegExp): Locator {
	const opts = { name, exact: typeof name === 'string' };
	return scope
		.getByRole('button', opts)
		.or(scope.getByRole('menuitem', opts))
		.or(scope.getByRole('link', opts))
		.or(scope.getByRole('menuitemcheckbox', opts))
		.or(scope.getByRole('option', opts))
		.or(scope.getByRole('tab', opts))
		.or(scope.getByRole('checkbox', opts))
		.or(scope.getByRole('combobox', opts));
}

/** Click a control. A styled checkbox or switch draws over its own <input> (often 1x1 px), so a click at the input's
 * position may land elsewhere: the input gets the click event itself, as from a click on the styled box. */
export async function activate(target: Locator) {
	const input = await target.evaluate((e) => e.tagName === 'INPUT').catch(() => false);
	await (input ? target.dispatchEvent('click') : target.click());
}

/** Choose an action on a message: directly in its toolbar, or in its "More" menu. */
export async function messageAction(page: Page, text: string, action: string) {
	const msg = message(page, text);
	await msg.scrollIntoViewIfNeeded();
	await msg.hover();
	const direct = control(msg, action);
	if (await direct.first().isVisible().catch(() => false)) {
		await activate(direct.first());
		return;
	}
	await msg.getByRole('button', { name: 'More', exact: true }).click();
	await activate(control(page.getByRole('menu'), action).first());
}

export async function messageMenuOffers(page: Page, text: string, action: string): Promise<boolean> {
	const msg = message(page, text);
	await msg.hover();
	if (await control(msg, action).first().isVisible().catch(() => false)) return true;
	await msg.getByRole('button', { name: 'More', exact: true }).click();
	const offered = await control(page.getByRole('menu'), action).first().isVisible().catch(() => false);
	await page.keyboard.press('Escape');
	return offered;
}

export const todosButton = (page: Page) => control(page, /^To-dos\b/).first();

/** Open the To-dos page and wait until it is there (its "Add to-do" control; with no to-dos the page may show an
 * empty state instead of the two sections). */
export async function openTodos(page: Page) {
	await todosButton(page).click();
	await expect(control(page, 'Add to-do').first()).toBeVisible({ timeout: 30_000 });
}

/** The section heading ("In progress" / "Completed") with whatever shows its count. */
export const section = (page: Page, name: string) => page.getByText(name, { exact: false }).first().locator('xpath=..');

/** The innermost element that holds a to-do's text and its actions: a button other than one that is the to-do's
 * text itself (the text may be a link-like button to its message). */
export function todoRow(page: Page, text: string): Locator {
	const notTheText = new RegExp(`^(?!.*${text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`);
	return page
		.locator('li, [role="listitem"], [role="row"], article, div')
		.filter({ hasText: text })
		.filter({ has: page.getByRole('button', { name: notTheText }) })
		.last();
}

/** Does the page say why a title is not accepted: an alert, a message in words, or the Title field marked invalid
 * with a description (aria-describedby)? */
export async function titleRejectionShown(page: Page): Promise<boolean> {
	if (await page.getByRole('alert').or(page.getByText(/required|empty|at most|200|too long|maximum/i)).first().isVisible().catch(() => false)) {
		return true;
	}
	const field = page.getByRole('textbox', { name: 'Title' }).or(page.getByLabel('Title')).first();
	return field
		.evaluate((e) => {
			if (e.getAttribute('aria-invalid') !== 'true') return false;
			const ids = (e.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean);
			return ids.some((id) => (document.getElementById(id)?.textContent || '').trim().length > 0);
		})
		.catch(() => false);
}

/** Is the to-do with `text` listed under `heading`? Sections are told apart by document order. */
export async function inSection(page: Page, text: string, heading: 'In progress' | 'Completed'): Promise<boolean> {
	const item = page.getByText(text, { exact: false }).first();
	if (!(await item.isVisible().catch(() => false))) return false;
	const order = await page.evaluate(
		({ text }) => {
			const all = [...document.querySelectorAll('body *')];
			const pos = (pred: (e: Element) => boolean) => all.findIndex(pred);
			const own = (e: Element) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent!.trim().length);
			return {
				progress: pos((e) => own(e) && /^In progress\b/.test(e.textContent!.trim())),
				completed: pos((e) => own(e) && /^Completed\b/.test(e.textContent!.trim())),
				item: pos((e) => own(e) && e.textContent!.includes(text)),
			};
		},
		{ text },
	);
	if (order.item < 0 || order.progress < 0 || order.completed < 0) return false;
	const [first, second] = order.progress < order.completed ? ['In progress', 'Completed'] : ['Completed', 'In progress'];
	const inFirst = order.item > Math.min(order.progress, order.completed) && order.item < Math.max(order.progress, order.completed);
	return heading === (inFirst ? first : second);
}

/** Choose an action on a to-do on the To-dos page: on its row directly, or in the row's menu. */
export async function todoAction(page: Page, text: string, action: string) {
	const row = todoRow(page, text);
	await row.hover();
	const direct = control(row, action);
	if (await direct.first().isVisible().catch(() => false)) {
		await activate(direct.first());
		return;
	}
	await row.getByRole('button', { name: /more|options|actions|menu/i }).first().click();
	await activate(control(page.getByRole('menu').or(page.getByRole('listbox')), action).first()); // in the menu it opened
}

/** Pick an option of a control (a <select>, or a button that opens a menu or listbox). */
export async function choose(page: Page, controlName: string, option: string | RegExp) {
	const select = page.getByRole('combobox', { name: controlName });
	if (await select.first().isVisible().catch(() => false)) {
		const tag = await select.first().evaluate((e) => e.tagName);
		if (tag === 'SELECT') {
			const labels = await select.first().locator('option').allTextContents();
			const label = labels.find((l) => (typeof option === 'string' ? l.includes(option) : option.test(l)));
			await select.first().selectOption({ label: label! });
			return;
		}
		await select.first().click();
	} else {
		await control(page, new RegExp(`^${controlName}`)).first().click();
	}
	await control(page, option).or(page.getByText(option)).last().click();
}
