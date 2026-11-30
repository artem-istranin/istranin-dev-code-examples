// Hidden acceptance tests of SPEC.md that go through the web interface. Each test title starts with the requirement it
// verifies. The interface is found by the labels SPEC.md fixes (IF-01), not by any implementation detail.
import { expect, test, type Page } from '@playwright/test';

import {
	addTodo,
	api,
	choose,
	control,
	createRoom,
	inSection,
	listAll,
	message,
	messageAction,
	messageMenuOffers,
	openRoom,
	openTodos,
	post,
	section,
	titleRejectionShown,
	todoAction,
	todoRow,
	todos,
	todosButton,
	uiLogin,
	world,
} from './lib';

const SNIPPET = 'Can you post the summary'; // the start of Kenji's message (to-dos may show it shortened)

async function addOwnTodo(page: Page, title: string) {
	await control(page, 'Add to-do').first().click();
	const field = page.getByRole('textbox', { name: 'Title' }).or(page.getByLabel('Title')).first();
	await field.fill(title);
	const submit = page.getByRole('dialog').getByRole('button', { name: /^(add|save|create)/i });
	if (await submit.first().isVisible().catch(() => false)) await submit.first().click();
	else await field.press('Enter');
}

const pageText = (page: Page) => page.locator('main').or(page.locator('body')).first().innerText();

test('FR-01 Add a message to the to-dos', async ({ page, request }) => {
	const { maria, engineering, text } = await world(request);
	await uiLogin(page, maria);
	await openRoom(page, engineering);
	await messageAction(page, text, 'Add to to-dos');
	await expect.poll(async () => (await listAll(request, maria)).todos.length).toBe(1);
	await openTodos(page);
	await expect.poll(() => inSection(page, SNIPPET, 'In progress')).toBe(true);
});

test('FR-02 The action menu offers removal', async ({ page, request }) => {
	const { maria, engineering, text, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await uiLogin(page, maria);
	await openRoom(page, engineering);
	expect(await messageMenuOffers(page, text, 'Remove from to-dos')).toBe(true);
	expect(await messageMenuOffers(page, text, 'Add to to-dos')).toBe(false);
});

test('FR-03 The marker is private', async ({ browser, request }) => {
	const { maria, kenji, engineering, text, mid } = await world(request);
	await addTodo(request, maria, { mid });
	const marker = (page: Page) =>
		message(page, text).locator('[aria-label*="to-do" i], [title*="to-do" i], [aria-label*="todo" i], [title*="todo" i], [data-qa*="todo" i]');
	for (const [user, expected] of [[maria, true], [kenji, false]] as const) {
		const page = await (await browser.newContext()).newPage();
		await uiLogin(page, user);
		await openRoom(page, engineering);
		await expect(message(page, text)).toBeVisible();
		await page.mouse.move(0, 0); // no hover: only the marker, not the message's action toolbar
		if (expected) await expect(marker(page).first()).toBeVisible();
		else await expect(marker(page)).toHaveCount(0);
	}
});

test('FR-04 Remove from the message', async ({ page, request }) => {
	const { maria, engineering, text, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await uiLogin(page, maria);
	await openRoom(page, engineering);
	await messageAction(page, text, 'Remove from to-dos');
	await expect.poll(async () => (await listAll(request, maria)).todos.length).toBe(0);
});

test('FR-07 To-dos button', async ({ page, request }) => {
	const { maria } = await world(request);
	await addTodo(request, maria, { title: 'open one' });
	await addTodo(request, maria, { title: 'open two' });
	const done = await addTodo(request, maria, { title: 'done one' });
	await todos.update(request, maria, { todoId: done._id, completed: true });
	await uiLogin(page, maria);
	await expect(todosButton(page)).toContainText('2');
	await openTodos(page);
});

test('FR-08 Two sections with counts', async ({ page, request }) => {
	const { maria } = await world(request);
	await addTodo(request, maria, { title: 'open one' });
	await addTodo(request, maria, { title: 'open two' });
	const done = await addTodo(request, maria, { title: 'done one' });
	await todos.update(request, maria, { todoId: done._id, completed: true });
	await uiLogin(page, maria);
	await openTodos(page);
	await expect(section(page, 'In progress')).toContainText('2');
	await expect(section(page, 'Completed')).toContainText('1');
});

test('FR-09 Message details', async ({ page, request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await uiLogin(page, maria);
	await openTodos(page);
	const row = todoRow(page, SNIPPET);
	await expect(row).toContainText(kenji.username);
	await expect(row).toContainText(engineering.name);
	const rest = (await row.innerText()).replace(/Can you post[^\n]*/, '');
	expect(rest).toMatch(/today|yesterday|\d{1,2}:\d{2}|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d{1,2}[./-]\d{1,2}/i);
});

test('FR-10 Jump to the message', async ({ page, request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	const reply = `Reply in the thread ${Date.now()}`;
	const replyId = await post(request, kenji, engineering._id, reply, mid);
	await addTodo(request, maria, { mid: replyId });
	await uiLogin(page, maria);
	await openTodos(page);
	await page.getByText(reply).first().click();
	await expect.poll(() => page.url()).toMatch(new RegExp(`${engineering.name}|${engineering._id}`));
	expect(page.url()).toMatch(new RegExp(`${mid}|${replyId}`));
	await expect(message(page, reply)).toBeVisible();
});

test('FR-11 Mark complete', async ({ page, request }) => {
	const { maria, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await uiLogin(page, maria);
	await openTodos(page);
	await todoAction(page, SNIPPET, 'Mark complete');
	await expect.poll(() => inSection(page, SNIPPET, 'Completed')).toBe(true);
	expect((await listAll(request, maria)).todos[0].completed).toBe(true);
});

test('FR-12 Mark incomplete', async ({ page, request }) => {
	const { maria, mid } = await world(request);
	const t = await addTodo(request, maria, { mid });
	await todos.update(request, maria, { todoId: t._id, completed: true });
	await uiLogin(page, maria);
	await openTodos(page);
	await todoAction(page, SNIPPET, 'Mark incomplete');
	await expect.poll(() => inSection(page, SNIPPET, 'In progress')).toBe(true);
	expect((await listAll(request, maria)).todos[0].completed).toBe(false);
});

test('FR-13 Remove on the page', async ({ page, request }) => {
	const { maria, engineering, text, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await uiLogin(page, maria);
	await openTodos(page);
	await todoAction(page, SNIPPET, 'Remove');
	const confirm = page.getByRole('dialog').getByRole('button', { name: /^(remove|delete|yes|confirm)/i });
	if (await confirm.first().isVisible().catch(() => false)) await confirm.first().click();
	await expect(page.getByText(SNIPPET)).toHaveCount(0);
	expect((await listAll(request, maria)).todos).toHaveLength(0);
	await openRoom(page, engineering);
	expect(await messageMenuOffers(page, text, 'Add to to-dos')).toBe(true);
});

test('FR-14 Own to-do', async ({ page, request }) => {
	const { maria } = await world(request);
	await uiLogin(page, maria);
	await openTodos(page);
	await addOwnTodo(page, 'Book the venue');
	await expect.poll(() => inSection(page, 'Book the venue', 'In progress')).toBe(true);
	expect((await listAll(request, maria)).todos[0]).toMatchObject({ title: 'Book the venue', message: null });
});

test('FR-15 Edit an own to-do title', async ({ page, request }) => {
	const { maria } = await world(request);
	await addTodo(request, maria, { title: 'Book the venue' });
	await uiLogin(page, maria);
	await openTodos(page);
	await todoAction(page, 'Book the venue', 'Edit');
	const field = page.getByRole('textbox', { name: 'Title' }).or(page.getByLabel('Title')).or(page.locator('input:focus, textarea:focus')).first();
	await field.fill('Book the venue for March');
	const save = page.getByRole('dialog').getByRole('button', { name: /^(save|update|edit)/i });
	if (await save.first().isVisible().catch(() => false)) await save.first().click();
	else await field.press('Enter');
	await expect(page.getByText('Book the venue for March').first()).toBeVisible();
	await expect.poll(async () => (await listAll(request, maria)).todos[0].title).toBe('Book the venue for March');
});

test('FR-16 Invalid titles', async ({ page, request }) => {
	const { maria } = await world(request);
	await uiLogin(page, maria);
	await openTodos(page);
	for (const title of ['', 'x'.repeat(201)]) {
		await addOwnTodo(page, title).catch(() => undefined); // a disabled submit button is fine too
		await expect.poll(() => titleRejectionShown(page), { message: `explains why "${title.slice(0, 10)}" is not saved` }).toBe(true);
		expect((await listAll(request, maria)).todos).toHaveLength(0);
		await page.keyboard.press('Escape');
		await page.reload();
	}
});

async function threeTodos(request: Parameters<typeof world>[0]) {
	const w = await world(request);
	const random = await createRoom(request, w.admin, 'random', [w.maria, w.kenji]);
	const newer = `Lunch at noon? ${Date.now()}`;
	const newerId = await post(request, w.kenji, random._id, newer);
	return { ...w, random, newer, newerId };
}

const order = async (page: Page, texts: string[]) => {
	const all = await pageText(page);
	return texts.map((t) => all.indexOf(t));
};

test('FR-17 Default order', async ({ page, request }) => {
	const { maria, mid, newerId } = await threeTodos(request);
	await addTodo(request, maria, { mid });
	await addTodo(request, maria, { mid: newerId });
	await uiLogin(page, maria);
	await openTodos(page);
	const [kenjis, lunch] = await order(page, [SNIPPET, 'Lunch at noon']);
	expect(lunch).toBeGreaterThanOrEqual(0);
	expect(lunch).toBeLessThan(kenjis);
});

test('FR-18 Sort by message date', async ({ page, request }) => {
	const { maria, mid, newerId } = await threeTodos(request);
	await addTodo(request, maria, { mid: newerId }); // added before Kenji's older message
	await addTodo(request, maria, { mid });
	await addTodo(request, maria, { title: 'Book the venue' });
	await uiLogin(page, maria);
	await openTodos(page);
	await choose(page, 'Sort', /message date/i);
	await expect
		.poll(async () => {
			const [lunch, kenjis, own] = await order(page, ['Lunch at noon', SNIPPET, 'Book the venue']);
			return lunch >= 0 && lunch < kenjis && kenjis < own;
		})
		.toBe(true);
});

test('FR-19 Filter by room', async ({ page, request }) => {
	const { maria, mid, newerId, engineering } = await threeTodos(request);
	await addTodo(request, maria, { mid });
	await addTodo(request, maria, { mid: newerId });
	await addTodo(request, maria, { title: 'Book the venue' });
	await uiLogin(page, maria);
	await openTodos(page);
	await choose(page, 'Filter', engineering.name);
	await expect(page.getByText('Lunch at noon')).toHaveCount(0);
	await expect(page.getByText('Book the venue')).toHaveCount(0);
	await expect(page.getByText(SNIPPET).first()).toBeVisible();
});

test('FR-20 Edited message', async ({ page, request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await api(request, 'POST', 'chat.update', kenji.auth, { roomId: engineering._id, msgId: mid, text: 'Please post it by 10:00' });
	await uiLogin(page, maria);
	await openTodos(page);
	await expect(page.getByText('Please post it by 10:00').first()).toBeVisible();
});

test('FR-21 Deleted message', async ({ page, request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await api(request, 'POST', 'chat.delete', kenji.auth, { roomId: engineering._id, msgId: mid });
	await uiLogin(page, maria);
	await openTodos(page);
	await expect(page.getByText('Message deleted').first()).toBeVisible();
	await expect(page.getByText(SNIPPET)).toHaveCount(0);
});

test('FR-22 Lost access', async ({ page, request }) => {
	const { admin, maria, kenji } = await world(request);
	const leads = await createRoom(request, admin, 'leads', [maria, kenji], true);
	const secret = `Budget numbers for next year ${Date.now()}`;
	await addTodo(request, maria, { mid: await post(request, kenji, leads._id, secret) });
	await api(request, 'POST', 'groups.kick', admin.auth, { roomId: leads._id, userId: maria._id });
	await uiLogin(page, maria);
	await openTodos(page);
	await expect(page.getByText('No access').first()).toBeVisible();
	const shown = await pageText(page);
	expect(shown).not.toContain('Budget numbers');
	expect(shown).not.toContain(leads.name);
	expect(shown).not.toContain(kenji.username);
});

async function twoWindows(browser: import('@playwright/test').Browser, user: { username: string }) {
	const context = await browser.newContext();
	const first = await context.newPage();
	await uiLogin(first, user);
	const second = await context.newPage();
	await second.goto('/home');
	await openTodos(first);
	await openTodos(second);
	return [first, second] as const;
}

test('FR-23 Live update', async ({ browser, request }) => {
	const { maria, mid } = await world(request);
	await addTodo(request, maria, { title: 'Book the venue' });
	const [first, second] = await twoWindows(browser, maria);
	await todoAction(second, 'Book the venue', 'Mark complete');
	await expect.poll(() => inSection(first, 'Book the venue', 'Completed'), { timeout: 10_000 }).toBe(true);
	await addTodo(request, maria, { mid }); // added elsewhere (another window, the API)
	await expect(first.getByText(SNIPPET).first()).toBeVisible({ timeout: 10_000 });
	await todoAction(second, 'Book the venue', 'Remove');
	const confirm = second.getByRole('dialog').getByRole('button', { name: /^(remove|delete|yes|confirm)/i });
	if (await confirm.first().isVisible().catch(() => false)) await confirm.first().click();
	await expect(first.getByText('Book the venue')).toHaveCount(0, { timeout: 10_000 });
});

test('IF-01 Labels', async ({ page, request }) => {
	const { maria, engineering, text } = await world(request);
	await addTodo(request, maria, { title: 'Book the venue' }); // the sections may only show once there is a to-do
	await uiLogin(page, maria);
	await openRoom(page, engineering);
	expect(await messageMenuOffers(page, text, 'Add to to-dos')).toBe(true);
	await openTodos(page);
	await expect(page.getByText('In progress').first()).toBeVisible();
	await expect(page.getByText('Completed').first()).toBeVisible();
	for (const label of ['Add to-do', /^Sort\b/, /^Filter\b/]) {
		await expect(control(page, label).first(), String(label)).toBeVisible();
	}
});

test('NF-02 Performance', async ({ page, request }) => {
	test.setTimeout(300_000);
	const { maria } = await world(request);
	for (let i = 0; i < 500; i += 25) {
		await Promise.all(Array.from({ length: 25 }, (_, j) => addTodo(request, maria, { title: `Item ${i + j + 1}` })));
	}
	await uiLogin(page, maria);
	await openTodos(page); // warm-up: the first visit compiles the page in the dev server
	await page.goto('/home');
	await expect(todosButton(page)).toBeVisible();
	const start = Date.now();
	await todosButton(page).click();
	await expect(section(page, 'In progress')).toContainText('500', { timeout: 10_000 });
	await expect(page.getByText('Item 500', { exact: true }).first()).toBeVisible({ timeout: 10_000 });
	expect(Date.now() - start, 'ms until a page of 500 to-dos is shown').toBeLessThan(1000);
});

test('NF-03 Responsiveness', async ({ browser, request }) => {
	const { maria } = await world(request);
	await addTodo(request, maria, { title: 'Book the venue' });
	const [first, second] = await twoWindows(browser, maria);
	await expect(second.getByText('Book the venue').first()).toBeVisible();
	const start = Date.now();
	await todoAction(second, 'Book the venue', 'Mark complete');
	await expect.poll(() => inSection(first, 'Book the venue', 'Completed'), { timeout: 10_000, intervals: [100] }).toBe(true);
	expect(Date.now() - start, 'ms until the other window shows the change').toBeLessThan(2000);
});
