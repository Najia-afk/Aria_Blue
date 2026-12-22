// The UI gate is independent of the server's hard-off and readiness gates.
const AriaDelegationPoll = (() => {
    function create({ enabled, host, cards, fetchSnapshot, setTimer, clearTimer, interval = 5000 }) {
        const view = cards.snapshotView(host);
        let session = '';
        let generation = 0;
        let inFlight = false;
        let timer = null;
        const invalidated = new Set();

        function stop() {
            session = '';
            generation++;
            if (timer !== null) clearTimer(timer);
            timer = null;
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
            try {
                const response = await fetchSnapshot(request.session);
                if (!response.ok) throw new Error('Snapshot unavailable');
                const snapshot = await response.json();
                if (current !== generation) return;
                if (view.apply(request, snapshot) && snapshot.scope_available === false) session = '';
            } catch (_) {
                if (current === generation) view.fail(request);
            } finally {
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
                void poll();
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
