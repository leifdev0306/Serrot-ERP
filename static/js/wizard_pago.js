/* Wizard de pago: catálogo dinámico, presupuesto y confirmación. */
(() => {
    const config = window.SERROT_PAYMENT_CONFIG || {};
    const EPSILON_CENTS = 2;
    const state = {
        mode: config.mode || 'AUTO',
        search: config.search || '',
        page: 1,
        budget: 0,
        assignments: new Map(),
        loading: false,
    };

    const parseCents = value => {
        const text = String(value ?? '').trim();
        if (!/^\d+(?:\.\d{0,2})?$/.test(text)) return null;
        const [whole, fraction = ''] = text.split('.');
        const cents = Number(whole) * 100 + Number((fraction + '00').slice(0, 2));
        return Number.isSafeInteger(cents) ? cents : null;
    };
    const money = cents => '$' + (Math.max(0, cents) / 100).toFixed(2);
    const moneyValue = cents => (cents / 100).toFixed(2);
    const sumAssignments = () => [...state.assignments.values()]
        .reduce((sum, item) => sum + item.amount, 0);

    function saveDraft() {
        if (!config.draftKey) return;
        try {
            localStorage.setItem(config.draftKey, JSON.stringify({
                mode: state.mode,
                search: state.search,
                budget: moneyValue(state.budget),
                assignments: [...state.assignments.values()],
            }));
        } catch (error) {
            console.warn('No se pudo guardar el borrador del pago.', error);
        }
    }

    function restoreDraft(searchInput) {
        if (!config.restoreDraft || !config.draftKey) return;
        try {
            const draft = JSON.parse(localStorage.getItem(config.draftKey) || 'null');
            if (!draft || typeof draft !== 'object') return;
            if (!config.initialBudget) state.budget = parseCents(draft.budget) ?? 0;
            if (!config.search && !searchInput.value && typeof draft.search === 'string') {
                state.search = draft.search.slice(0, 100);
                searchInput.value = state.search;
            }
            if (draft.mode !== state.mode || !Array.isArray(draft.assignments)) return;
            draft.assignments.forEach(item => {
                if (!item || typeof item !== 'object') return;
                const id = Number(item.id);
                const amount = parseCents(item.amount);
                if (!Number.isSafeInteger(id) || id <= 0 || amount === null
                    || typeof item.label !== 'string') return;
                const maximums = Object.fromEntries(
                    Object.entries(item.maximums || {}).map(([mode, value]) => [
                        mode,
                        parseCents(value) ?? 0,
                    ]),
                );
                state.assignments.set(id, {
                    id,
                    label: item.label.slice(0, 100),
                    amount,
                    maximum: maximums[state.mode] ?? parseCents(item.maximum) ?? 0,
                    maximums,
                });
            });
        } catch (error) {
            console.warn('No se pudo recuperar el borrador del pago.', error);
        }
    }

    function currentMaximum(row) {
        const mode = state.mode;
        const key = mode === 'DEPOSITO' ? 'pendDep'
            : mode === 'SALDO' ? 'pendSal'
                : mode === 'GASTO_EXTRA' ? 'max' : 'pendTotal';
        return parseCents(row.dataset[key]) ?? 0;
    }

    function showCatalogError(message) {
        const section = document.getElementById('catalog-section');
        const error = document.createElement('div');
        error.className = 'alert alert-danger';
        error.setAttribute('role', 'alert');
        error.textContent = message;
        section.replaceChildren(error);
    }

    function updateCatalogRows() {
        document.querySelectorAll('#catalog-results .cat-item').forEach(row => {
            const item = state.assignments.get(Number(row.dataset.id));
            const add = row.querySelector('.cat-add');
            const selected = row.querySelector('.cat-selected-info');
            row.classList.toggle('selected', Boolean(item));
            add.style.display = item ? 'none' : 'flex';
            selected.style.display = item ? 'flex' : 'none';
            if (item) selected.querySelector('.cat-selected-amt').textContent = money(item.amount);
        });
    }

    function renderSelections() {
        const list = document.getElementById('selections-list');
        if (!state.assignments.size) {
            list.replaceChildren();
            const empty = document.createElement('div');
            empty.className = 'selection-empty selections-empty';
            const icon = document.createElement('i');
            icon.className = 'fa-solid fa-hand-pointer';
            const text = document.createElement('p');
            text.textContent = 'Selecciona contenedores del catálogo para asignarles un monto.';
            empty.append(icon, text);
            list.append(empty);
            return;
        }

        list.replaceChildren(...[...state.assignments.values()].map(item => {
            const row = document.createElement('div');
            row.className = 'selection-item sel-item';
            row.dataset.id = String(item.id);
            if (!item.amount || item.amount > item.maximum) row.classList.add('invalid');

            const dot = document.createElement('span');
            dot.className = 'sel-item-dot';
            const info = document.createElement('div');
            info.className = 'sel-info sel-item-info';
            const label = document.createElement('strong');
            label.textContent = item.label;
            const max = document.createElement('span');
            max.className = 'sel-max';
            max.textContent = state.mode === 'GASTO_EXTRA'
                ? 'Gasto extra'
                : 'Máximo: ' + money(item.maximum);
            info.append(label, max);

            const amount = document.createElement('input');
            amount.type = 'number';
            amount.className = 'sel-amount';
            amount.min = '0.01';
            amount.step = '0.01';
            amount.value = item.amount ? moneyValue(item.amount) : '';
            amount.setAttribute('aria-label', 'Monto para ' + item.label);
            amount.addEventListener('input', () => {
                item.amount = parseCents(amount.value) ?? 0;
                row.classList.toggle('invalid', !item.amount || item.amount > item.maximum);
                updateTotals();
                updateCatalogRows();
                saveDraft();
            });

            const amountWrap = document.createElement('div');
            amountWrap.className = 'sel-item-amount';
            amountWrap.append(amount);

            const remove = document.createElement('button');
            remove.type = 'button';
            remove.className = 'sel-remove sel-item-remove';
            remove.title = 'Quitar selección';
            remove.setAttribute('aria-label', 'Quitar ' + item.label);
            remove.innerHTML = '<i class="fa-solid fa-xmark"></i>';
            remove.addEventListener('click', () => removeAssignment(item.id, true));

            row.append(dot, info, amountWrap, remove);
            return row;
        }));
    }

    function updateTotals() {
        const assigned = sumAssignments();
        const remaining = state.budget - assigned;
        const budgetInput = document.getElementById('budget-input');
        const assignedElement = document.getElementById('total-assigned');
        const remainingElement = document.getElementById('total-remaining');
        const countElement = document.getElementById('count-selected');
        const clearButton = document.getElementById('btn-clear-all');
        const confirmButton = document.getElementById('btn-confirm');
        const progress = document.getElementById('budget-progress-fill');
        const progressBar = document.querySelector('.budget-progress');
        const budgetUsed = document.getElementById('budget-used');
        const budgetPercent = document.getElementById('budget-percent');
        const percent = state.budget > 0 ? (assigned / state.budget) * 100 : 0;
        const validItems = [...state.assignments.values()].every(item =>
            item.amount > 0 && item.amount <= item.maximum,
        );
        const valid = state.budget > 0
            && state.assignments.size > 0
            && validItems
            && assigned <= state.budget + EPSILON_CENTS;

        budgetInput.value = state.budget ? moneyValue(state.budget) : '';
        assignedElement.textContent = money(assigned);
        remainingElement.textContent = remaining < 0 ? '-' + money(-remaining) : money(remaining);
        remainingElement.classList.remove('pos', 'neg', 'zero');
        remainingElement.classList.add(
            remaining < -EPSILON_CENTS ? 'neg'
                : Math.abs(remaining) <= EPSILON_CENTS ? 'zero' : 'pos',
        );
        progress.style.width = Math.min(Math.max(percent, 0), 100) + '%';
        progressBar.setAttribute('aria-valuenow', String(Math.min(Math.max(Math.round(percent), 0), 100)));
        progress.classList.remove('over', 'full');
        if (assigned > state.budget + EPSILON_CENTS) progress.classList.add('over');
        else if (state.budget > 0 && Math.abs(remaining) <= EPSILON_CENTS) {
            progress.classList.add('full');
        }
        budgetUsed.textContent = money(assigned);
        budgetPercent.textContent = Math.round(percent) + '%';
        countElement.textContent = String(state.assignments.size);
        clearButton.style.display = state.assignments.size ? 'inline-flex' : 'none';
        confirmButton.disabled = !valid || state.loading;
        confirmButton.classList.toggle('btn-confirm-ready', valid && !state.loading);
        confirmButton.innerHTML = !state.budget
            ? '<i class="fa-solid fa-arrow-up"></i> Define un presupuesto'
            : !state.assignments.size
                ? '<i class="fa-solid fa-list-check"></i> Selecciona contenedores'
                : !validItems
                    ? '<i class="fa-solid fa-triangle-exclamation"></i> Revisa los montos'
                    : assigned > state.budget + EPSILON_CENTS
                        ? '<i class="fa-solid fa-triangle-exclamation"></i> Excede por ' + money(assigned - state.budget)
                        : '<i class="fa-solid fa-check"></i> Confirmar pago · ' + money(assigned);

        document.querySelectorAll('.selection-item').forEach(row => {
            const item = state.assignments.get(Number(row.dataset.id));
            row.classList.toggle('invalid', !item || !item.amount || item.amount > item.maximum);
        });
        updateCatalogRows();
    }

    function usarSaldoFavor(monto) {
        const cents = parseCents(monto);
        if (cents === null || cents <= 0) {
            showToast('error', 'No hay saldo a favor disponible.');
            return;
        }
        state.budget = cents;
        const method = document.getElementById('metodo-pago');
        method.value = 'SALDO_FAVOR';
        onMetodoChange();
        updateTotals();
        saveDraft();
        showToast(
            'success',
            'Presupuesto establecido en ' + money(cents) + ' usando el saldo a favor.',
        );
    }

    function itemFromRow(row, amount) {
        const depositMaximum = parseCents(row.dataset.pendDep) ?? 0;
        const balanceMaximum = parseCents(row.dataset.pendSal) ?? 0;
        const totalMaximum = parseCents(row.dataset.pendTotal) ?? 0;
        const expenseMaximum = parseCents(row.dataset.max) ?? 0;
        return {
            id: Number(row.dataset.id),
            label: row.dataset.label || '',
            amount,
            maximum: currentMaximum(row),
            maximums: {
                DEPOSITO: depositMaximum,
                SALDO: balanceMaximum,
                AUTO: totalMaximum,
                TOTAL: totalMaximum,
                GASTO_EXTRA: expenseMaximum,
            },
        };
    }

    function addFromCatalog(button) {
        const row = button.closest('.cat-item');
        const id = Number(row.dataset.id);
        if (state.assignments.has(id)) return;

        const input = row.querySelector('.cat-amount');
        const maximum = currentMaximum(row);
        const remaining = state.budget - sumAssignments();
        let amount = parseCents(input.value);
        if (amount === null) {
            amount = Math.min(maximum, Math.max(remaining, 0));
            input.value = amount ? moneyValue(amount) : '';
        }
        if (amount <= 0 || amount > maximum || amount > remaining + EPSILON_CENTS) {
            input.setCustomValidity('El monto debe respetar el máximo del contenedor y el presupuesto.');
            input.reportValidity();
            input.setCustomValidity('');
            return;
        }

        state.assignments.set(id, itemFromRow(row, amount));
        document.getElementById('search-input').value = '';
        document.getElementById('search-clear').style.display = 'none';
        state.search = '';
        state.page = 1;
        renderSelections();
        updateTotals();
        saveDraft();
        loadCatalog({page: 1});
    }

    function removeAssignment(id, clearSearch) {
        state.assignments.delete(Number(id));
        renderSelections();
        updateTotals();
        saveDraft();
        if (clearSearch && document.getElementById('search-input').value) {
            document.getElementById('search-input').value = '';
            document.getElementById('search-clear').style.display = 'none';
            state.search = '';
            loadCatalog({page: 1});
        }
    }

    let requestSequence = 0;
    async function loadCatalog(options = {}) {
        const section = document.getElementById('catalog-section');
        if (!config.catalogUrl) {
            showCatalogError('No se configuró la URL del catálogo.');
            return;
        }
        const requestId = ++requestSequence;
        state.page = options.page || 1;
        state.loading = true;
        updateTotals();
        section.setAttribute('aria-busy', 'true');

        const url = new URL(config.catalogUrl, window.location.origin);
        url.searchParams.set('modo', state.mode);
        url.searchParams.set('q', state.search);
        url.searchParams.set('page', String(state.page));
        try {
            const response = await fetch(url, {
                headers: {'X-Requested-With': 'XMLHttpRequest'},
                credentials: 'same-origin',
            });
            if (!response.ok) throw new Error('Respuesta HTTP ' + response.status);
            const html = await response.text();
            if (requestId !== requestSequence) return;
            const parsed = new DOMParser().parseFromString(html, 'text/html');
            const result = parsed.querySelector('#catalog-results');
            if (!result) throw new Error('La respuesta del catálogo no tiene el formato esperado.');
            section.replaceChildren(document.importNode(result, true));
            if (config.initialContainerId) {
                const initialRow = section.querySelector(
                    `.cat-item[data-id="${Number(config.initialContainerId)}"]`,
                );
                if (initialRow) {
                    state.assignments.set(
                        Number(config.initialContainerId),
                        itemFromRow(initialRow, 0),
                    );
                    config.initialContainerId = '';
                    renderSelections();
                }
            }
            const address = new URL(window.location.href);
            address.searchParams.set('modo', state.mode);
            if (state.search) address.searchParams.set('q', state.search);
            else address.searchParams.delete('q');
            if (state.page > 1) address.searchParams.set('page', String(state.page));
            else address.searchParams.delete('page');
            window.history.replaceState({}, '', address);
            updateCatalogRows();
        } catch (error) {
            if (requestId !== requestSequence) return;
            console.error('No se pudo cargar el catálogo de pagos.', error);
            showCatalogError('No se pudo actualizar el catálogo. Recarga la página o inténtalo de nuevo.');
        } finally {
            if (requestId === requestSequence) {
                state.loading = false;
                section.removeAttribute('aria-busy');
                updateTotals();
            }
        }
    }

    function setMode(mode) {
        if (state.mode === mode) return;
        state.mode = mode;
        state.page = 1;
        state.assignments.forEach(item => {
            item.maximum = item.maximums[mode] ?? 0;
        });
        document.querySelectorAll('.mode-tab').forEach(tab =>
            tab.classList.toggle('active', tab.dataset.modo === mode),
        );
        updateModeInfo();
        renderSelections();
        updateTotals();
        saveDraft();
        loadCatalog({page: 1});
    }

    function openConfirmModal() {
        const assigned = sumAssignments();
        const items = [...state.assignments.values()];
        if (!state.budget || !items.length || assigned > state.budget + EPSILON_CENTS
            || items.some(item => item.amount <= 0 || item.amount > item.maximum)) {
            updateTotals();
            return;
        }
        const modal = document.getElementById('confirm-modal');
        document.getElementById('summary-count').textContent = String(items.length);
        document.getElementById('summary-modo').textContent =
            document.querySelector('.mode-tab.active')?.querySelector('span')?.textContent.trim() || state.mode;
        const method = document.getElementById('metodo-pago');
        document.getElementById('summary-metodo').textContent =
            method.options[method.selectedIndex].text;
        document.getElementById('summary-total').textContent = money(assigned);
        document.getElementById('hf-tipo-pago').value = state.mode;
        document.getElementById('hf-presupuesto').value = moneyValue(state.budget);
        document.getElementById('hf-asignaciones').value = JSON.stringify(items.map(item => ({
            tipo: 'contenedor',
            id: item.id,
            monto: moneyValue(item.amount),
        })));
        document.getElementById('hf-search').value = state.search;
        modal.classList.add('open');
        modal.setAttribute('aria-hidden', 'false');
        document.getElementById('metodo-pago').focus();
    }

    function closeConfirmModal() {
        const modal = document.getElementById('confirm-modal');
        modal.classList.remove('open');
        modal.setAttribute('aria-hidden', 'true');
        document.getElementById('btn-confirm').focus();
    }

    function onMetodoChange() {
        const method = document.getElementById('metodo-pago');
        const isCredit = method.value === 'CREDITO';
        document.getElementById('credito-selector').style.display = isCredit ? 'block' : 'none';
        document.getElementById('credito-id').required = isCredit;
        document.getElementById('summary-metodo').textContent =
            method.options[method.selectedIndex].text;
    }

    function updateModeInfo() {
        const active = document.querySelector('.mode-tab.active');
        const description = document.getElementById('mode-info-text');
        if (active && description) description.textContent = active.dataset.desc || '';
    }

    let searchTimeout;
    function onSearchInput(value) {
        state.search = value.trim();
        state.page = 1;
        document.getElementById('search-clear').style.display = value ? 'grid' : 'none';
        window.clearTimeout(searchTimeout);
        searchTimeout = window.setTimeout(() => {
            saveDraft();
            loadCatalog({page: 1});
        }, 250);
    }

    function clearSearch() {
        const input = document.getElementById('search-input');
        input.value = '';
        document.getElementById('search-clear').style.display = 'none';
        window.clearTimeout(searchTimeout);
        state.search = '';
        state.page = 1;
        saveDraft();
        loadCatalog({page: 1});
        input.focus();
    }

    function initialize() {
        const searchInput = document.getElementById('search-input');
        const budgetInput = document.getElementById('budget-input');
        state.search = searchInput.value.trim();
        state.budget = parseCents(config.initialBudget) ?? 0;
        const initialAssignments = document.getElementById('initial-payment-assignments');
        if (initialAssignments) {
            JSON.parse(initialAssignments.textContent).forEach(item => {
                state.assignments.set(Number(item.id), {
                    id: Number(item.id),
                    label: item.label,
                    amount: parseCents(item.amount) ?? 0,
                    maximum: parseCents(item.maximum) ?? 0,
                    maximums: Object.fromEntries(
                        Object.entries(item.maximums || {}).map(([mode, amount]) => [
                            mode,
                            parseCents(amount) ?? 0,
                        ]),
                    ),
                });
            });
        }
        restoreDraft(searchInput);
        document.getElementById('search-clear').style.display = state.search ? 'grid' : 'none';

        searchInput.addEventListener('input', () => onSearchInput(searchInput.value));
        document.getElementById('search-clear').addEventListener('click', clearSearch);
        budgetInput.addEventListener('input', () => {
            state.budget = parseCents(budgetInput.value) ?? 0;
            updateTotals();
            saveDraft();
        });
        document.querySelectorAll('.quick-budget-btn').forEach(button => {
            button.addEventListener('click', () => {
                state.budget = parseCents(button.dataset.budget) ?? 0;
                updateTotals();
                saveDraft();
            });
        });
        document.querySelectorAll('.mode-tab').forEach(button =>
            button.addEventListener('click', () => setMode(button.dataset.modo)),
        );
        document.getElementById('btn-clear-all').addEventListener('click', () => {
            state.assignments.clear();
            renderSelections();
            updateTotals();
            saveDraft();
        });
        document.getElementById('btn-confirm').addEventListener('click', openConfirmModal);
        const useSaldoButton = document.getElementById('use-saldo-favor');
        if (useSaldoButton) {
            useSaldoButton.addEventListener('click', () => usarSaldoFavor(config.saldoFavor));
        }
        document.getElementById('confirm-modal').addEventListener('click', event => {
            if (event.target.id === 'confirm-modal') closeConfirmModal();
        });
        document.addEventListener('keydown', event => {
            if (event.key === 'Escape' && document.getElementById('confirm-modal').classList.contains('open')) {
                closeConfirmModal();
            }
        });
        document.getElementById('confirm-form').addEventListener('submit', event => {
            const assigned = sumAssignments();
            if (!state.budget || !state.assignments.size || assigned > state.budget + EPSILON_CENTS
                || [...state.assignments.values()].some(item =>
                    item.amount <= 0 || item.amount > item.maximum,
                )) {
                event.preventDefault();
                closeConfirmModal();
                updateTotals();
                return;
            }
            document.getElementById('hf-tipo-pago').value = state.mode;
            document.getElementById('hf-presupuesto').value = moneyValue(state.budget);
            document.getElementById('hf-asignaciones').value = JSON.stringify(
                [...state.assignments.values()].map(item => ({
                    tipo: 'contenedor',
                    id: item.id,
                    monto: moneyValue(item.amount),
                })),
            );
            try {
                localStorage.removeItem(config.draftKey);
            } catch (error) {
                console.warn('No se pudo borrar el borrador del pago.', error);
            }
        });

        onMetodoChange();
        updateModeInfo();
        renderSelections();
        const initialContainerId = config.initialContainerId;
        if (initialContainerId) {
            const row = document.querySelector(
                `.cat-item[data-id="${Number(initialContainerId)}"]`,
            );
            if (row) {
                state.assignments.set(
                    Number(initialContainerId),
                    itemFromRow(row, 0),
                );
                config.initialContainerId = '';
                renderSelections();
                updateCatalogRows();
            }
        }
        updateTotals();
        if (initialContainerId) {
            const row = document.querySelector(
                `.cat-item[data-id="${Number(initialContainerId)}"]`,
            );
            if (row) {
                const amountInput = document.querySelector(
                    `#selections-list .sel-item[data-id="${Number(initialContainerId)}"] .sel-amount`,
                );
                if (amountInput) amountInput.focus();
            }
        }
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initialize, {once: true});
    } else {
        initialize();
    }

    window.cargarCatalogo = options => loadCatalog(options || {});
    window.onAddClick = element => addFromCatalog(element);
    window.onRemoveFromCatalog = element => removeAssignment(
        Number(element.closest('.cat-item').dataset.id),
        false,
    );
    window.onMetodoChange = onMetodoChange;
    window.closeConfirmModal = closeConfirmModal;
    window.clearSearch = clearSearch;
    window.usarSaldoFavor = usarSaldoFavor;

    document.addEventListener('keydown', event => {
        if (event.key === '/' && !event.target.matches('input, textarea, select')) {
            event.preventDefault();
            document.getElementById('search-input').focus();
        } else if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
            const button = document.getElementById('btn-confirm');
            if (!button.disabled && !document.getElementById('confirm-modal').classList.contains('open')) {
                event.preventDefault();
                openConfirmModal();
            }
        }
    });
})();
