(function exposeSensorPolling(global) {
    global.getSensorConnectionLabel = function getSensorConnectionLabel(failureCount) {
        if (failureCount >= 3) return 'OFFLINE';
        if (failureCount > 0) return `RETRYING (${failureCount}/3)`;
        return 'CONNECTED';
    };

    global.createSensorPollingLoop = function createSensorPollingLoop(poll, options = {}) {
        if (typeof poll !== 'function') {
            throw new TypeError('poll must be a function');
        }

        const documentRef = options.documentRef || global.document;
        const intervalMs = options.intervalMs ?? 1000;
        const schedule = options.setTimeoutFn || global.setTimeout.bind(global);
        const cancel = options.clearTimeoutFn || global.clearTimeout.bind(global);

        if (!documentRef || typeof documentRef.addEventListener !== 'function') {
            throw new TypeError('A document-like object is required');
        }

        let timer = null;
        let inFlight = false;
        let stopped = false;
        let consecutiveFailures = 0;

        async function runPoll() {
            timer = null;
            if (stopped || documentRef.hidden || inFlight) return;

            inFlight = true;
            try {
                const result = await poll();
                consecutiveFailures = 0;
                options.onSuccess?.(result);
            } catch (error) {
                consecutiveFailures += 1;
                options.onFailure?.(error, consecutiveFailures);
            } finally {
                inFlight = false;
                if (!stopped && !documentRef.hidden) {
                    timer = schedule(runPoll, intervalMs);
                }
            }
        }

        function onVisibilityChange() {
            if (documentRef.hidden) {
                if (timer !== null) cancel(timer);
                timer = null;
                options.onPause?.();
                return;
            }

            if (timer !== null) cancel(timer);
            timer = null;
            options.onResume?.();
            if (!inFlight) void runPoll();
        }

        documentRef.addEventListener('visibilitychange', onVisibilityChange);
        if (!documentRef.hidden) void runPoll();

        return {
            stop() {
                stopped = true;
                if (timer !== null) cancel(timer);
                timer = null;
                documentRef.removeEventListener?.('visibilitychange', onVisibilityChange);
            },
            get inFlight() {
                return inFlight;
            },
            get consecutiveFailures() {
                return consecutiveFailures;
            }
        };
    };
})(typeof window !== 'undefined' ? window : globalThis);
