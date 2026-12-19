/**
 * The activity chart of the tickets (14-W): tickets by UTC day and state, stacked, as the goal board
 * drew its goals. Shared by /tickets (its first block) and Home (beside the headline figures).
 * Loaded after operator-status.js (readApi) and tickets.js (the catalog helpers); drawn with the
 * Chart.js the page loads.
 *
 * Everything drawn is the answer of GET /tickets/activity: its days, its states, its counts and its
 * note. The names and colours of the states are the catalog's. Nothing here writes markup.
 */

const TICKET_ACTIVITY_PATH = '/tickets/activity';
// Chart.js may still be loading when the answer is there: how long to wait, and how often.
const TICKET_CHART_WAIT_MS = 2000;
const TICKET_CHART_TRIES = 5;
// The bar of a state the catalog gives no colour.
const TICKET_STATE_NO_COLOUR = '#8b949e';

// What each canvas shows, to draw it again when the theme changes.
const ticketActivityShown = {};
const ticketActivityCharts = {};

function ticketChartColours() {
    const style = getComputedStyle(document.documentElement);
    return {
        text: style.getPropertyValue('--text-secondary').trim() || '#9e9e9e',
        grid: style.getPropertyValue('--border-subtle').trim() || 'rgba(255,255,255,0.05)',
    };
}

function ticketStateColour(catalog, state) {
    const colour = catalogEntry(catalog, 'states', state).colour;
    return TICKET_COLOUR.test(colour || '') ? colour : TICKET_STATE_NO_COLOUR;
}

// The days of the answer in order, and one stack for each of its states.
function ticketActivityData(catalog, answer) {
    const days = Object.keys(answer.by_day).sort();
    return {
        labels: days,
        datasets: answer.states.map(state => ({
            label: catalogLabel(catalog, 'states', state),
            data: days.map(day => (answer.by_day[day] || {})[state] || 0),
            backgroundColor: ticketStateColour(catalog, state),
            borderWidth: 0,
            borderRadius: 2,
        })),
    };
}

function drawTicketActivity(canvas, triesLeft = TICKET_CHART_TRIES) {
    const shown = ticketActivityShown[canvas.id];
    if (!shown) return;
    if (typeof Chart === 'undefined') {
        if (triesLeft > 0) setTimeout(() => drawTicketActivity(canvas, triesLeft - 1), TICKET_CHART_WAIT_MS);
        return;
    }
    if (ticketActivityCharts[canvas.id]) ticketActivityCharts[canvas.id].destroy();
    const colours = ticketChartColours();
    ticketActivityCharts[canvas.id] = new Chart(canvas.getContext('2d'), {
        type: 'bar',
        data: ticketActivityData(shown.catalog, shown.answer),
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { position: 'bottom', labels: { color: colours.text } },
                title: { display: true, text: `Tickets by day and state, last ${shown.answer.days} days`, color: colours.text },
            },
            scales: {
                x: { stacked: true, ticks: { color: colours.text }, grid: { color: colours.grid } },
                y: { stacked: true, ticks: { color: colours.text, stepSize: 1 }, grid: { color: colours.grid } },
            },
        },
    });
}

// Read the activity and draw it on the canvas `canvasId`; the line `noteId` says how the days are
// counted, in the API's words, or that the API did not answer.
async function showTicketActivity(canvasId, noteId, catalog) {
    const canvas = document.getElementById(canvasId);
    const note = document.getElementById(noteId);
    const answer = await readApi(TICKET_ACTIVITY_PATH);
    const known = Boolean(answer) && Array.isArray(answer.states) && Boolean(answer.by_day) && typeof answer.by_day === 'object';
    canvas.hidden = !known;
    note.classList.toggle('unavailable', !known);
    note.textContent = known ? apiValueText(answer.note) : 'The activity of the tickets is not available.';
    if (!known) {
        delete ticketActivityShown[canvasId];
        return;
    }
    ticketActivityShown[canvasId] = { catalog, answer };
    drawTicketActivity(canvas);
}

window.addEventListener('aria-theme-changed', () => {
    Object.keys(ticketActivityShown).forEach(id => drawTicketActivity(document.getElementById(id)));
});
