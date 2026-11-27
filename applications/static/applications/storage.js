const key = "project-application";
let memory = {};

export function readDraft() {
    try {
        return JSON.parse(sessionStorage.getItem(key)) || memory;
    } catch {
        return memory;
    }
}

export function saveDraft(values) {
    memory = values;
    try {
        sessionStorage.setItem(key, JSON.stringify(values));
    } catch {
        return;
    }
}
