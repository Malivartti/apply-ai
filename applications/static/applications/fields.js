function paragraph(text, className) {
    const element = document.createElement("p");
    element.textContent = text;
    if (className) element.className = className;
    return element;
}

function issueCard(issue, labels) {
    const blocking = issue.severity === "blocking";
    const item = document.createElement("li");
    item.className = blocking ? "issue blocking" : "issue";
    const heading = document.createElement("strong");
    heading.textContent = blocking ? "Нужно исправить: " : "Рекомендация: ";
    const description = paragraph(issue.comment);
    description.prepend(heading);
    item.append(description, paragraph(`Как улучшить: ${issue.hint}`, "hint"));
    const related = labels.get(issue.related_field);
    if (related) item.append(paragraph(`Связанное поле: ${related}`, "hint"));
    return item;
}

function renderReview(field, entry, stale, labels) {
    const badge = field.querySelector(".field-result");
    const issues = field.querySelector(".issues");
    const blocking = entry?.status === "needs_work";
    const current = Boolean(entry) && !stale;
    field.dataset.review = current ? (blocking ? "blocking" : "ok") : "";
    badge.hidden = !current;
    badge.textContent = blocking ? "!" : "✓";
    badge.setAttribute("aria-label", blocking ? "Нужно исправить" : "Без критических замечаний");

    issues.replaceChildren();
    issues.hidden = !entry?.issues.length;
    issues.toggleAttribute("data-stale", stale);
    if (!issues.hidden) {
        if (stale) {
            const notice = document.createElement("li");
            notice.className = "muted";
            notice.textContent = "Замечания к предыдущей версии";
            issues.append(notice);
        }
        issues.append(...entry.issues.map(issue => issueCard(issue, labels)));
    }
}

export function applicationFields(form) {
    const elements = Array.from(form.querySelectorAll("[data-field]"));
    const controls = elements.map(field => field.querySelector("input, textarea"));
    const labels = new Map(elements.map(field => [
        field.dataset.field, field.querySelector("label").firstChild.textContent.trim(),
    ]));

    function updateCount(control) {
        const count = form.querySelector(`#${control.name}-count`);
        count.textContent = `${[...control.value].length}/${control.maxLength}`;
    }

    return {
        read: () => Object.fromEntries(controls.map(control => [control.name, control.value])),
        write(values = {}) {
            for (const control of controls) {
                control.value = values[control.name] ?? "";
                updateCount(control);
            }
        },
        onInput(callback) {
            for (const control of controls) {
                control.addEventListener("input", () => {
                    updateCount(control);
                    this.clearError(control.name);
                    callback();
                });
            }
        },
        clearError(name) {
            const control = form.elements.namedItem(name);
            control.removeAttribute("aria-invalid");
            form.querySelector(`#${name}-error`).hidden = true;
        },
        clearErrors() {
            for (const control of controls) this.clearError(control.name);
        },
        showErrors(errors) {
            let firstInvalid;
            for (const control of controls) {
                const messages = errors[control.name];
                if (!messages?.length) continue;
                const error = form.querySelector(`#${control.name}-error`);
                error.textContent = messages.join(" ");
                error.hidden = false;
                control.setAttribute("aria-invalid", "true");
                firstInvalid ??= control;
            }
            return firstInvalid;
        },
        renderReview(entries, changedFields) {
            for (const field of elements) {
                const name = field.dataset.field;
                renderReview(field, entries?.[name], changedFields.has(name), labels);
            }
        },
    };
}

export function sameFields(left, right) {
    return Boolean(left && right)
        && Object.keys(left).length === Object.keys(right).length
        && Object.entries(left).every(([name, value]) => value.trim() === right[name]?.trim());
}
