/** @odoo-module */
// Helpers shared by all the dynamic accounting reports.

// 1,234,567.89  (also accepts strings that already contain commas)
export function formatAmount(value) {
    if (value === null || value === undefined || value === "" || value === false) {
        return "";
    }
    const num = typeof value === "number" ? value : parseFloat(String(value).replace(/,/g, ""));
    if (isNaN(num)) {
        return value;
    }
    return num.toLocaleString("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
}

// Filters live in sessionStorage, one key per report, so they survive opening a record and coming back.
export function saveFilters(key, data) {
    try {
        sessionStorage.setItem(key, JSON.stringify(data));
    } catch (e) {
        console.error("Could not save filters for " + key, e);
    }
}

export function loadFilters(key) {
    try {
        return JSON.parse(sessionStorage.getItem(key) || "null");
    } catch (e) {
        console.error("Could not read filters for " + key, e);
        return null;
    }
}

// Analytic accounts for the 'Analytic' dropdown.
export async function fetchAnalytics(orm) {
    try {
        return await orm.searchRead("account.analytic.account", [], ["name"]);
    } catch (e) {
        console.error("Could not load analytic accounts", e);
        return [];
    }
}

// Add or remove one id from a list of selected ids (returns a NEW list).
export function toggleId(list, id) {
    return list.includes(id) ? list.filter((x) => x !== id) : [...list, id];
}

// Which groups (accounts / partners) are OPEN (unfolded) on screen right now?
// Used by Print PDF / Export XLSX so the printout looks like the screen:
// folded groups print only their total line, unfolded ones print their lines too.
export function expandedGroups(names, expandedMap) {
    return (names || []).filter((name) => expandedMap && expandedMap[name]);
}
