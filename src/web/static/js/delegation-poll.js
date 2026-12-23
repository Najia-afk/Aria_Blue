// Asks for the handed-on work of the open chat, one request at a time, and drops answers that came too late.
const AriaDelegationPoll = (() => {
    function create({ enabled, host, cards, fetchSnapshot, setTimer, clearTimer, interval = 5000, timeout = 15000, onSnapshot = null, onStop = null, onAskAgain = null, onDrawn = null }) {
        if (enabled === true && typeof AbortController !== 'function') throw new Error('AbortController unavailable');
        const view = cards.snapshotView(host, { onStop, onAskAgain, onDrawn });
        let session = '';
        let generation = 0;
        let inFlight = false;
        let timer = null;
        let aborter = null;
        const invalidated = new Set();

        function stop() {
            session = '';
            generation++;
            if (timer !== null) clearTimer(timer);
            timer = null;
            if (aborter) aborter.abort();
            view.invalidate();
        }

        async function poll() {
            if (enabled !== true || !session || inFlight) return;
            const current = generation;
            const request = view.begin(session);
            if (!request) {
                session = '';
                return;
            }
            inFlight = true;
            const controller = new AbortController();
            aborter = controller;
            let timedOut = false;
            const deadline = setTimer(() => {
                timedOut = true;
                if (current === generation) view.fail(request);
                controller.abort();
            }, timeout);
            try {
                const response = await fetchSnapshot(request.session, controller.signal);
                if (!response.ok) throw new Error('Snapshot unavailable');
                const snapshot = await response.json();
                if (current !== generation || timedOut) return;
                if (view.apply(request, snapshot)) {
                    if (snapshot.scope_available === false) session = '';
                    else if (onSnapshot) onSnapshot(snapshot);
                }
            } catch (_) {
                if (current === generation) view.fail(request);
            } finally {
                clearTimer(deadline);
                if (aborter === controller) aborter = null;
                inFlight = false;
                if (session) {
                    if (current !== generation) {
                        void poll();
                    } else {
                        timer = setTimer(() => {
                            timer = null;
                            void poll();
                        }, interval);
                    }
                }
            }
        }

        return {
            setSession(parent) {
                stop();
                if (enabled !== true || !parent || invalidated.has(parent)) return;
                session = parent;
                if (inFlight) {
                    const request = view.begin(session);
                    if (request) view.fail(request);
                } else {
                    void poll();
                }
            },
            erase(parent) {
                invalidated.add(parent);
                if (parent === session) stop();
            },
            stop,
        };
    }

    return { create };
})();

if (typeof module !== 'undefined') module.exports = AriaDelegationPoll;
