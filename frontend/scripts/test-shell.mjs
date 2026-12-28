import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

function worker() {
  const events = {}, removed = [], notices = [];
  const self = {
    location: {origin:'https://chat.example'},
    addEventListener: (name, f) => { events[name] = f; },
    clients: {claim() {}},
    registration: {showNotification: (title, options) => notices.push({title, options})}
  };
  const caches = {
    keys: async () => ['another-app', 'quantumshield-shell-v1', 'quantumshield-shell-v2'],
    delete: key => removed.push(key)
  };
  runInNewContext(readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8'),
    {self, caches, URL, fetch: () => Promise.resolve({status:503})});
  return {events, removed, notices};
}

test('activation only rotates the application shell', async () => {
  const {events, removed} = worker();
  let pending;
  events.activate({waitUntil(p) { pending = p; }});
  await pending;
  assert.deepEqual(removed, ['quantumshield-shell-v1']);
});

test('cache handles public assets, never room links or other origins', () => {
  const {events} = worker();
  function handled(path, method = 'GET') {
    let result = false;
    events.fetch({request:{url:new URL(path, 'https://chat.example').href, method},
      respondWith(){ result = true; }});
    return result;
  }
  assert.ok(handled('/assets/main.js'));
  assert.ok(handled('/'));
  for (const url of ['/api', '/rooms/1', '/?room=example', 'https://other.example/assets/main.js'])
    assert.equal(handled(url), false);
  assert.equal(handled('/', 'POST'), false);
});

test('incoming push text and destinations never reach the notification', () => {
  const {events, notices} = worker();
  events.push({data:{json:()=>({body:'private',url:'https://other.example'})}, waitUntil(){}});
  assert.equal(notices[0].options.data.url, '/');
  assert.ok(!JSON.stringify(notices).includes('private'));
});
