export function profilePicker(element, onChange) {
    const search = element.querySelector("#profile-search");
    const buttons = Array.from(element.querySelectorAll("[data-faculty]"));
    const noResults = element.querySelector("#no-profiles");
    const groups = buttons.map(button => {
        const list = document.getElementById(button.getAttribute("aria-controls"));
        const options = Array.from(list.querySelectorAll(".profile-option"));
        return {button, list, options, count: button.querySelector(".faculty-count"), name: button.querySelector(".faculty-name").textContent};
    });
    const checkboxes = Array.from(element.querySelectorAll("input[type=checkbox]"));
    let active = null;

    function update(openFirst = false) {
        const query = search.value.trim().toLocaleLowerCase("ru");
        const available = [];
        for (const group of groups) {
            const nameMatches = group.name.toLocaleLowerCase("ru").includes(query);
            const checked = group.options.filter(option => option.querySelector("input").checked).length;
            group.count.textContent = checked;
            group.count.hidden = !checked;
            group.count.setAttribute("aria-label", `Выбрано: ${checked}`);
            for (const option of group.options) {
                option.hidden = !nameMatches && !option.querySelector(".profile-choice").textContent.toLocaleLowerCase("ru").includes(query);
            }
            group.button.hidden = group.options.every(option => option.hidden);
            if (!group.button.hidden) available.push(group);
        }
        if (!available.includes(active)) active = openFirst ? (available[0] ?? null) : null;
        for (const group of groups) {
            group.button.setAttribute("aria-expanded", String(group === active));
            group.list.hidden = group !== active;
        }
        noResults.hidden = Boolean(available.length);
    }

    function selectedIds() {
        return checkboxes.filter(checkbox => checkbox.checked).map(checkbox => Number(checkbox.value));
    }

    for (const group of groups) {
        group.button.addEventListener("click", () => {
            active = active === group ? null : group;
            update();
        });
    }
    search.addEventListener("input", () => update(true));
    element.addEventListener("click", event => {
        const button = event.target.closest(".profile-description-toggle");
        if (!button) return;
        const description = document.getElementById(button.getAttribute("aria-controls"));
        const expanded = description.hidden;
        description.hidden = !expanded;
        button.setAttribute("aria-expanded", String(expanded));
        button.querySelector(".description-action").textContent = expanded ? "Скрыть" : "Описание";
    });

    element.addEventListener("change", event => {
        if (event.target.type !== "checkbox") return;
        update();
        onChange(selectedIds());
    });

    return {
        setSelection(ids) {
            const selected = new Set(ids);
            for (const checkbox of checkboxes) checkbox.checked = selected.has(Number(checkbox.value));
            active = groups.find(group => group.options.some(option => option.querySelector("input").checked))
                ?? groups[0];
            search.value = "";
            update();
        },
        selectedIds,
        setAvailable(visible, busy) {
            element.hidden = !visible;
            search.disabled = busy;
            for (const control of [...buttons, ...checkboxes]) control.disabled = busy;
        },
    };
}
