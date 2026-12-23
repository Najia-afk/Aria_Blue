// Follows the turn of the open chat while one runs: asks every few seconds, one question at a time,
// only while the tab is visible, slower for a long turn, and stops when the turn is over.
const AriaTurnWatch = (() => {
    const FAST_MS = 3000, STEADY_MS = 5000, SLOW_MS = 10000;
    const pace = seconds => (seconds < 60 ? FAST_MS : seconds < 600 ? STEADY_MS : SLOW_MS);

    /**
     * `ask(sid)` reads the session and answers whether a turn runs (true, false, or undefined when it
     * is not known); it shows what it read itself. `running()` says what the page knows between two questions.
     */
    function create({ ask, running, seconds, hidden, setTimer, clearTimer }) {
        let session = '';
        let generation = 0;
        let asking = false;
        let again = false;
        let timer = null;

        function stopTimer() {
            if (timer !== null) clearTimer(timer);
            timer = null;
        }

        async function look() {
            stopTimer();
            if (!session) return;
            if (asking) {
                again = true;
                return;
            }
            const mine = generation;
            asking = true;
            try {
                await ask(session);
            } catch (_) { /* asked again below while the turn runs */ }
            asking = false;
            if (again || mine !== generation) {
                again = false;
                look();
            } else if (running() && !hidden()) {
                timer = setTimer(() => { timer = null; look(); }, pace(seconds()));
            }
        }

        return {
            /** The chat shown is `sid` ('' for none): one question now, more while its turn runs. */
            open(sid) {
                generation++;
                session = sid || '';
                look();
            },
            look,
            /** The tab is visible again, or something suggests that a turn runs. */
            wake() { if (session && timer === null) look(); },
            sleep: stopTimer,
        };
    }

    return { create, pace };
})();

if (typeof module !== 'undefined') module.exports = AriaTurnWatch;
