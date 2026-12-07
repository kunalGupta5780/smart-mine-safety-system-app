const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const source = fs.readFileSync(
    path.join(__dirname, '..', 'frontend', 'sensor-polling.js'),
    'utf8'
);

function createHarness(poll, options = {}) {
    const listeners = new Map();
    const documentRef = {
        hidden: false,
        addEventListener(name, callback) {
            listeners.set(name, callback);
        },
        removeEventListener(name) {
            listeners.delete(name);
        },
        changeVisibility(hidden) {
            this.hidden = hidden;
            listeners.get('visibilitychange')?.();
        }
    };
    let nextTimerId = 1;
    const timers = new Map();
    const delays = [];
    const context = {
        document: documentRef,
        setTimeout(callback, delay) {
            const id = nextTimerId++;
            timers.set(id, callback);
            delays.push(delay);
            return id;
        },
        clearTimeout(id) {
            timers.delete(id);
        }
    };
    context.globalThis = context;
    vm.runInNewContext(source, context, {filename: 'sensor-polling.js'});

    async function flush() {
        for (let index = 0; index < 8; index += 1) await Promise.resolve();
    }

    return {
        documentRef,
        delays,
        connectionLabel: context.getSensorConnectionLabel,
        loop: context.createSensorPollingLoop(poll, {
            ...options,
            documentRef,
            setTimeoutFn: context.setTimeout,
            clearTimeoutFn: context.clearTimeout
        }),
        async runNextTimer() {
            const entry = timers.entries().next().value;
            if (!entry) return false;
            timers.delete(entry[0]);
            entry[1]();
            await flush();
            return true;
        },
        pendingTimers: () => timers.size,
        flush
    };
}

function deferred() {
    let resolve;
    let reject;
    const promise = new Promise((res, rej) => {
        resolve = res;
        reject = rej;
    });
    return {promise, resolve, reject};
}

test('polls do not overlap, and the interval stays at one second', async () => {
    const requests = [];
    let active = 0;
    let maximumActive = 0;
    const harness = createHarness(() => {
        const request = deferred();
        requests.push(request);
        active += 1;
        maximumActive = Math.max(maximumActive, active);
        return request.promise.finally(() => { active -= 1; });
    });

    await harness.flush();
    assert.equal(requests.length, 1);
    harness.documentRef.changeVisibility(true);
    harness.documentRef.changeVisibility(false);
    await harness.flush();
    assert.equal(requests.length, 1, 'visibility resume must not overlap an active request');

    requests[0].resolve('first');
    await harness.flush();
    assert.equal(harness.delays.at(-1), 1000);
    assert.equal(await harness.runNextTimer(), true);
    assert.equal(requests.length, 2);
    assert.equal(maximumActive, 1);
    requests[1].resolve('second');
    await harness.flush();
    harness.loop.stop();
});

test('one failure followed by success recovers and resets the failure count', async () => {
    const failures = [];
    let calls = 0;
    const harness = createHarness(async () => {
        calls += 1;
        if (calls === 1) throw new Error('temporary failure');
        return 'ok';
    }, {
        onFailure: (_error, count) => failures.push(count)
    });

    await harness.flush();
    assert.deepEqual(failures, [1]);
    assert.equal(await harness.runNextTimer(), true);
    assert.equal(calls, 2);
    assert.equal(harness.loop.consecutiveFailures, 0);
    assert.equal(harness.connectionLabel(harness.loop.consecutiveFailures), 'CONNECTED');
    assert.equal(failures.length, 1);
    harness.loop.stop();
});

test('three consecutive failures trigger OFFLINE after retrying states', async () => {
    const failures = [];
    const harness = createHarness(async () => {
        throw new Error('backend unavailable');
    }, {
        onFailure: (_error, count) => failures.push(count)
    });

    await harness.flush();
    assert.deepEqual(failures, [1]);
    await harness.runNextTimer();
    await harness.runNextTimer();
    assert.deepEqual(failures, [1, 2, 3]);
    assert.equal(harness.loop.consecutiveFailures, 3);
    assert.equal(harness.connectionLabel(1), 'RETRYING (1/3)');
    assert.equal(harness.connectionLabel(2), 'RETRYING (2/3)');
    assert.equal(harness.connectionLabel(3), 'OFFLINE');
    harness.loop.stop();
});

test('hidden tabs stop scheduling; becoming visible polls immediately', async () => {
    let calls = 0;
    const harness = createHarness(async () => { calls += 1; });

    await harness.flush();
    assert.equal(calls, 1);
    harness.documentRef.changeVisibility(true);
    assert.equal(harness.pendingTimers(), 0);
    harness.documentRef.changeVisibility(false);
    await harness.flush();
    assert.equal(calls, 2);
    harness.loop.stop();
});
