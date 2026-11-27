import {newOperationKey, RequestError, request, runOperation} from "./api.js";
import {applicationFields, sameFields} from "./fields.js";
import {profilePicker} from "./profiles.js";
import {readDraft, saveDraft} from "./storage.js";

const form = document.getElementById("application-form");
const editor = applicationFields(form);
const fieldsContainer = document.getElementById("application-fields");
const csrfToken = form.elements.csrfmiddlewaretoken.value;
const reviewButton = document.getElementById("review-button");
const reviewAction = document.getElementById("review-action");
const reviewTooltip = document.getElementById("review-tooltip");
const nextStep = document.getElementById("next-step");
const descriptionStep = document.getElementById("description-step");
const directionsStep = document.getElementById("directions-step");
const directionsPreview = document.getElementById("directions-preview");
const matchButton = document.getElementById("match-button");
const draftActions = document.getElementById("draft-actions");
const submitAction = document.getElementById("submit-action");
const submitButton = document.getElementById("submit-button");
const selectionHint = document.getElementById("selection-hint");
const cancelButton = document.getElementById("cancel-button");
const formError = document.getElementById("form-error");
const reviewStatus = document.getElementById("review-status");
const matchStatus = document.getElementById("match-status");
const checkCount = document.getElementById("check-count");
const confirmation = document.getElementById("confirmation");
const reviewLimit = 3;

let local = readDraft();
let draft = {};
let busy = "";
let ready = false;

const picker = profilePicker(document.getElementById("profile-picker"), selectedIds => {
    persist({selection: {applicationId: draft.application.id, selectedIds}, pendingSubmission: null});
    render();
});

function persist(changes) {
    local = {...local, ...changes};
    saveDraft(local);
}

function reviewMessage({running, completed, stale, exhausted, critical, recommendations}) {
    if (running) return "Редактор проверяет текст заявки…";
    if (!completed) return "Заполните все поля и отправьте текст на проверку";
    if (stale) {
        return exhausted
            ? "Проверки закончились. Результат последней проверки относится к предыдущей версии текста. Можно перейти к выбору направлений."
            : "Текст изменился. Проверьте текущую версию заявки.";
    }
    if (critical) {
        return exhausted
            ? "Проверки закончились. В заявке остались критические замечания. Рекомендуем исправить их, а затем перейти к выбору направлений."
            : "В заявке есть критические замечания. Исправьте их и проверьте заявку ещё раз.";
    }
    if (recommendations) {
        return exhausted
            ? "Проверки закончились. Вы можете доработать текст с учётом рекомендаций или сразу перейти к выбору направлений."
            : "По заявке есть рекомендации. Вы можете учесть их и проверить текст ещё раз или перейти к выбору направлений.";
    }
    return "Замечаний нет. Можно перейти к выбору направлений.";
}

function renderReviewStatus(review, stale, exhausted, changedFields) {
    const entries = review?.review?.fields;
    const issues = Object.values(entries ?? {}).flatMap(field => field.issues);
    const critical = issues.some(issue => issue.severity === "blocking");
    const recommendations = issues.length > 0;
    const running = busy === "review";
    const warning = !running && !stale && critical;
    const limitNotice = !running && exhausted && !warning && (stale || recommendations);

    checkCount.textContent = `Проверок использовано: ${review?.used_checks ?? 0} из ${reviewLimit}`;
    reviewStatus.toggleAttribute("data-warning", warning);
    reviewStatus.toggleAttribute("data-limit", limitNotice);
    reviewStatus.textContent = reviewMessage({
        running, completed: Boolean(review), stale, exhausted, critical, recommendations,
    });
    editor.renderReview(entries, changedFields);
}

function renderMatchStatus(currentMatch) {
    if (busy === "match") {
        matchStatus.textContent = "Подбираем направления по содержанию заявки…";
    } else if (currentMatch) {
        matchStatus.textContent = draft.profile_match.recommended_profile_ids.length
            ? "ИИ предложил направления для проекта. Выбор можно изменить."
            : "Подходящих специальностей не найдено. Можно выбрать направления самостоятельно.";
    } else {
        matchStatus.textContent = "";
    }
}

function renderAiButton(button, running, disabled) {
    button.disabled = disabled;
    button.setAttribute("aria-busy", String(running));
}

function render() {
    const review = draft.review;
    const match = draft.profile_match;
    const currentFields = editor.read();
    const unchanged = sameFields(currentFields, draft.application?.fields);
    const changedFields = new Set(Object.entries(review?.reviewed_fields ?? {})
        .filter(([name, value]) => currentFields[name]?.trim() !== value.trim())
        .map(([name]) => name));
    const stale = Boolean(review && (review.stale || !unchanged));
    const exhausted = (review?.used_checks ?? 0) >= reviewLimit;
    const canMatch = Boolean(ready && (exhausted || (review?.can_proceed && !stale)));
    const currentMatch = Boolean(match && unchanged);
    const locked = Boolean(busy || !ready);

    fieldsContainer.disabled = locked;
    const alreadyReviewed = Boolean(review && !stale);
    const showReviewTooltip = alreadyReviewed && !locked && !exhausted;
    renderAiButton(reviewButton, busy === "review", locked || exhausted || alreadyReviewed);
    reviewTooltip.hidden = !showReviewTooltip;
    reviewAction.tabIndex = showReviewTooltip ? 0 : -1;
    if (showReviewTooltip) {
        reviewAction.setAttribute("aria-describedby", reviewTooltip.id);
    } else {
        reviewAction.removeAttribute("aria-describedby");
    }
    draftActions.hidden = !draft.application;
    cancelButton.disabled = locked || !draft.application;
    submitAction.hidden = !canMatch;
    renderAiButton(matchButton, busy === "match", locked || !canMatch || currentMatch);
    nextStep.hidden = !canMatch;
    directionsPreview.hidden = canMatch;
    const activeStep = canMatch ? directionsStep : descriptionStep;
    const inactiveStep = canMatch ? descriptionStep : directionsStep;
    inactiveStep.removeAttribute("aria-current");
    activeStep.setAttribute("aria-current", "step");
    matchButton.querySelector(".ai-button-label").textContent = currentMatch ? "Направления подобраны" : "Подобрать";
    const hasSelection = picker.selectedIds().length > 0;
    submitButton.disabled = locked || !canMatch || !hasSelection;
    selectionHint.hidden = hasSelection;
    submitButton.firstChild.textContent = busy === "submit" ? "Отправляем… " : "Отправить заявку ";
    picker.setAvailable(canMatch, locked);
    renderReviewStatus(review, stale, exhausted, changedFields);
    renderMatchStatus(currentMatch);
}

function showError(message = "") {
    formError.hidden = !message;
    formError.textContent = message;
}

async function refreshDraft(applyRecommendations = false) {
    const previousApplicationId = draft.application?.id;
    const {data} = await request(form.dataset.draftUrl);
    draft = data;
    const applicationId = draft.application?.id;
    const suggestions = draft.profile_match?.recommended_profile_ids ?? [];
    const saved = local.selection?.applicationId === applicationId ? local.selection?.selectedIds : null;
    if (applyRecommendations && applicationId) {
        const selectedIds = [...new Set([...(saved ?? []), ...suggestions])];
        picker.setSelection(selectedIds);
        persist({selection: {applicationId, selectedIds}});
    } else if (previousApplicationId !== applicationId) {
        picker.setSelection(saved ?? suggestions);
    }
}

function operationKey(kind, fields) {
    const operation = local.operation;
    if (operation?.kind !== kind || !sameFields(fields, operation.fields)) {
        persist({operation: {kind, fields, key: newOperationKey()}});
    }
    return local.operation.key;
}

async function checkOrMatch(kind, url) {
    const fields = editor.read();
    operationKey(kind, fields);
    try {
        await runOperation(
            url, fields, csrfToken,
            () => local.operation.key,
            key => persist({operation: {...local.operation, key}}),
        );
    } catch (error) {
        if (error instanceof RequestError && [400, 404, 409, 502, 503].includes(error.status)) {
            persist({operation: null});
        }
        try {
            await refreshDraft();
        } catch {
            ready = false;
        }
        throw error;
    }
    await refreshDraft(kind === "match");
    if (sameFields(fields, draft.application?.fields)) {
        editor.write(draft.application.fields);
        persist({fields: draft.application.fields, applicationId: draft.application.id, operation: null});
    } else {
        persist({operation: null});
    }
}

async function perform(kind, action) {
    if (busy) return;
    busy = kind;
    editor.clearErrors();
    showError();
    render();
    let firstInvalid;
    try {
        await action();
    } catch (error) {
        if (error instanceof RequestError) firstInvalid = editor.showErrors(error.fields);
        showError(firstInvalid ? "" : error.message);
    } finally {
        busy = "";
        render();
        firstInvalid?.focus();
        if (!formError.hidden) formError.scrollIntoView({block: "nearest"});
    }
}

function showConfirmation(id) {
    document.getElementById("confirmation-number").textContent = `Номер заявки: ${id}`;
    form.hidden = true;
    confirmation.hidden = false;
    confirmation.focus();
}

async function submitPending(payload) {
    persist({pendingSubmission: payload});
    try {
        const {data} = await request(form.dataset.submitUrl, payload, csrfToken);
        local = {};
        persist({submittedId: data.application.id});
        showConfirmation(data.application.id);
    } catch (error) {
        if (error instanceof RequestError && error.status < 500) {
            persist({pendingSubmission: null});
        }
        throw error;
    }
}

async function initialize() {
    editor.write(local.fields);
    if (local.submittedId) {
        showConfirmation(local.submittedId);
        return;
    }
    if (local.pendingSubmission) {
        try {
            await submitPending(local.pendingSubmission);
            return;
        } catch (error) {
            showError(error.message);
        }
    }
    try {
        await refreshDraft();
        if (local.applicationId && local.applicationId !== draft.application?.id) {
            local = {};
            saveDraft(local);
        }
        editor.write(local.fields ?? draft.application?.fields);
        ready = true;
    } catch {
        showError("Не удалось открыть черновик. Обновите страницу и попробуйте снова.");
    }
    render();
}

editor.onInput(() => {
    persist({fields: editor.read(), applicationId: draft.application?.id, pendingSubmission: null});
    showError();
    render();
});

reviewButton.addEventListener("click", () => perform("review", () => checkOrMatch("review", form.dataset.reviewUrl)));
matchButton.addEventListener("click", async () => {
    await perform("match", () => checkOrMatch("match", form.dataset.matchUrl));
    if (!document.getElementById("profile-picker").hidden) document.getElementById("profile-search").focus();
});
cancelButton.addEventListener("click", () => {
    if (!window.confirm("Удалить черновик заявки, результаты проверок и выбор направлений?")) return;
    perform("cancel", async () => {
        const url = form.dataset.cancelUrl.replace("/0/", `/${draft.application.id}/`);
        await request(url, {}, csrfToken);
        draft = {};
        local = {};
        saveDraft(local);
        editor.write();
        picker.setSelection([]);
    });
});
form.addEventListener("submit", event => {
    event.preventDefault();
    if (submitButton.disabled) return;
    const payload = {
        application_id: draft.application.id,
        match_id: sameFields(editor.read(), draft.application.fields) ? (draft.profile_match?.id ?? null) : null,
        fields: editor.read(),
        selected_profile_ids: picker.selectedIds(),
    };
    perform("submit", () => submitPending(payload));
});
document.getElementById("new-application").addEventListener("click", () => {
    local = {};
    saveDraft(local);
    window.location.reload();
});

initialize();
