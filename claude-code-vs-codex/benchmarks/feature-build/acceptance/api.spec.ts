// Hidden acceptance tests of SPEC.md that go through the REST API. Each test title starts with the requirement it verifies.
import { expect, test } from '@playwright/test';

import { addTodo, api, createRoom, createUser, listAll, post, todos, world } from './lib';

test('FR-05 No duplicates', async ({ request }) => {
	const { maria, mid } = await world(request);
	await addTodo(request, maria, { mid });
	const again = await todos.create(request, maria, { mid });
	expect(again.status).not.toBe(200);
	const { todos: list } = await listAll(request, maria);
	expect(list.filter((t: any) => t.message?._id === mid)).toHaveLength(1);
});

test('FR-06 Only readable messages', async ({ request }) => {
	const { admin, maria, kenji } = await world(request);
	const leads = await createRoom(request, admin, 'leads', [kenji], true);
	const secret = await post(request, kenji, leads._id, 'leads only');
	const res = await todos.create(request, maria, { mid: secret });
	expect(res.status).not.toBe(200);
	expect((await listAll(request, maria)).todos).toHaveLength(0);
});

test('IF-02 Create through the API', async ({ request }) => {
	const { maria, mid, engineering } = await world(request);
	const fromMessage = await todos.create(request, maria, { mid });
	expect(fromMessage.status).toBe(200);
	expect(fromMessage.body.todo.message).toMatchObject({ _id: mid, rid: engineering._id, status: 'available' });
	expect(fromMessage.body.todo.title).toBeNull();
	const own = await todos.create(request, maria, { title: 'Book the venue' });
	expect(own.status).toBe(200);
	expect(own.body.todo).toMatchObject({ title: 'Book the venue', message: null, completed: false });
});

test('IF-03 List through the API', async ({ request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	const mid2 = await post(request, kenji, engineering._id, 'second message');
	await addTodo(request, maria, { mid });
	await addTodo(request, maria, { mid: mid2 });
	const own = await addTodo(request, maria, { title: 'done already' });
	await todos.update(request, maria, { todoId: own._id, completed: true });

	const { status, body } = await todos.list(request, maria, `status=open&rid=${engineering._id}&count=1`);
	expect(status).toBe(200);
	expect(body.todos).toHaveLength(1);
	expect(body.total).toBe(2);
	expect(body.openCount).toBe(2);
	expect(body).toHaveProperty('count');
	expect(body).toHaveProperty('offset');

	const completed = await listAll(request, maria, 'status=completed');
	expect(completed.todos.map((t: any) => t._id)).toEqual([own._id]);
	expect((await listAll(request, maria)).todos).toHaveLength(3); // default status=all
});

test('IF-04 Update through the API', async ({ request }) => {
	const { maria } = await world(request);
	const own = await addTodo(request, maria, { title: 'Book the venue' });
	const { status, body } = await todos.update(request, maria, { todoId: own._id, completed: true, title: 'Venue booked' });
	expect(status).toBe(200);
	expect(body.todo).toMatchObject({ _id: own._id, completed: true, title: 'Venue booked' });
	expect(Date.parse(body.todo.completedAt)).not.toBeNaN();
	const reopened = await todos.update(request, maria, { todoId: own._id, completed: false });
	expect(reopened.body.todo).toMatchObject({ completed: false, completedAt: null });
});

test('IF-05 Delete through the API', async ({ request }) => {
	const { maria } = await world(request);
	const own = await addTodo(request, maria, { title: 'temporary' });
	const { status, body } = await todos.delete(request, maria, own._id);
	expect(status).toBe(200);
	expect(body.success).toBe(true);
	expect((await listAll(request, maria)).todos).toHaveLength(0);
});

test('IF-06 The to-do object', async ({ request }) => {
	const { admin, maria, kenji, engineering, mid } = await world(request);
	const leads = await createRoom(request, admin, 'leads', [maria, kenji], true);
	const readable = await addTodo(request, maria, { mid });
	const doomed = await post(request, kenji, engineering._id, 'to be deleted');
	const deleted = await addTodo(request, maria, { mid: doomed });
	const secret = await post(request, kenji, leads._id, 'leads only');
	const noAccess = await addTodo(request, maria, { mid: secret });
	const own = await addTodo(request, maria, { title: 'own' });
	expect((await api(request, 'POST', 'chat.delete', kenji.auth, { roomId: engineering._id, msgId: doomed })).status).toBe(200);
	expect((await api(request, 'POST', 'groups.kick', admin.auth, { roomId: leads._id, userId: maria._id })).status).toBe(200);

	const byId = Object.fromEntries((await listAll(request, maria)).todos.map((t: any) => [t._id, t]));
	for (const t of Object.values(byId) as any[]) {
		expect(Object.keys(t).sort()).toEqual(expect.arrayContaining(['_id', 'completed', 'completedAt', 'createdAt', 'message', 'title']));
	}
	expect(byId[own._id].message).toBeNull();
	expect(byId[readable._id].message).toMatchObject({
		_id: mid,
		rid: engineering._id,
		roomName: engineering.name,
		status: 'available',
		u: { _id: kenji._id, username: kenji.username },
	});
	expect(byId[readable._id].message.msg).toContain('Berlin');
	expect(Date.parse(byId[readable._id].message.ts)).not.toBeNaN();
	expect(byId[deleted._id].message).toMatchObject({ _id: doomed, status: 'deleted' });
	expect(byId[noAccess._id].message).toMatchObject({ _id: secret, status: 'noAccess', roomName: null });
	for (const id of [deleted._id, noAccess._id]) {
		for (const hidden of ['msg', 'u', 'ts']) expect(byId[id].message[hidden] ?? undefined).toBeUndefined();
	}
});

test('IF-07 Invalid input', async ({ request }) => {
	const { maria, mid } = await world(request);
	const mine = await addTodo(request, maria, { mid });
	for (const body of [{}, { mid, title: 'both' }, { title: '' }, { title: 'x'.repeat(201) }, { mid }]) {
		expect((await todos.create(request, maria, body)).status, JSON.stringify(body).slice(0, 60)).toBe(400);
	}
	expect((await todos.update(request, maria, { todoId: mine._id, title: 'not allowed' })).status).toBe(400);
});

test('IF-08 Unreadable message', async ({ request }) => {
	const { admin, maria, kenji } = await world(request);
	const leads = await createRoom(request, admin, 'leads', [kenji], true);
	const secret = await post(request, kenji, leads._id, 'leads only');
	expect((await todos.create(request, maria, { mid: secret })).status).toBe(403);
});

test('IF-09 Unknown or foreign to-do', async ({ request }) => {
	const { maria, kenji, mid } = await world(request);
	const kenjis = await addTodo(request, kenji, { mid });
	for (const id of ['doesNotExist123', kenjis._id]) {
		expect((await todos.update(request, maria, { todoId: id, completed: true })).status).toBe(404);
		expect((await todos.delete(request, maria, id)).status).toBe(404);
	}
	expect((await todos.create(request, maria, { mid: 'doesNotExist123' })).status).toBe(404);
	expect((await listAll(request, kenji)).todos[0].completed).toBe(false);
});

test('NF-01 Privacy', async ({ request }) => {
	const { admin, maria, kenji, mid } = await world(request);
	const hers = await addTodo(request, maria, { mid });
	for (const other of [kenji, admin]) {
		const list = await listAll(request, other);
		expect(list.todos.map((t: any) => t._id)).not.toContain(hers._id);
		expect((await todos.update(request, other, { todoId: hers._id, completed: true })).status).toBe(404);
		expect((await todos.delete(request, other, hers._id)).status).toBe(404);
		expect((await todos.list(request, other, `userId=${maria._id}`)).body.todos ?? []).not.toContainEqual(
			expect.objectContaining({ _id: hers._id }),
		);
	}
	const info = await api(request, 'GET', `users.info?userId=${maria._id}`, kenji.auth); // no count leaks either
	expect(JSON.stringify(info.body)).not.toMatch(/todo/i);
	const still = await listAll(request, maria);
	expect(still.todos).toHaveLength(1);
	expect(still.todos[0].completed).toBe(false);
	expect(still.openCount).toBe(1);
});

test('DM-01 One owner', async ({ request }) => {
	const { maria, kenji, mid } = await world(request);
	const hers = await addTodo(request, maria, { mid });
	const his = await addTodo(request, kenji, { mid });
	expect(hers._id).not.toBe(his._id);
	expect((await listAll(request, maria)).todos.map((t: any) => t._id)).toEqual([hers._id]);
	expect((await listAll(request, kenji)).todos.map((t: any) => t._id)).toEqual([his._id]);
});

test('DM-02 Message or title', async ({ request }) => {
	const { maria, mid } = await world(request);
	expect((await todos.create(request, maria, { mid, title: 'both' })).status).toBe(400);
	expect((await todos.create(request, maria, {})).status).toBe(400);
	expect((await listAll(request, maria)).todos).toHaveLength(0);
});

test('DM-03 One to-do per message per owner', async ({ request }) => {
	const { maria, mid } = await world(request);
	await addTodo(request, maria, { mid });
	await todos.create(request, maria, { mid });
	await todos.create(request, maria, { mid });
	expect((await listAll(request, maria)).todos).toHaveLength(1);
});

test('DM-04 Message data is not copied', async ({ request }) => {
	const { maria, kenji, engineering, mid } = await world(request);
	await addTodo(request, maria, { mid });
	const edited = 'Please post it by 10:00';
	expect((await api(request, 'POST', 'chat.update', kenji.auth, { roomId: engineering._id, msgId: mid, text: edited })).status).toBe(200);
	expect((await listAll(request, maria)).todos[0].message.msg).toBe(edited);
});

test('DM-05 To-dos outlive their message', async ({ request }) => {
	const { admin, maria, kenji, engineering } = await world(request);
	const doomed = await post(request, kenji, engineering._id, 'to be deleted');
	await addTodo(request, maria, { mid: doomed });
	const temp = await createRoom(request, admin, 'temp', [maria, kenji]);
	await addTodo(request, maria, { mid: await post(request, kenji, temp._id, 'in a room that goes away') });
	await api(request, 'POST', 'chat.delete', kenji.auth, { roomId: engineering._id, msgId: doomed });
	await api(request, 'POST', 'channels.kick', admin.auth, { roomId: temp._id, userId: maria._id });
	expect((await listAll(request, maria)).todos).toHaveLength(2);
});
