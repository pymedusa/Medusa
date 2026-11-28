/* The legacy API explorer intentionally runs without an application framework. */
document.addEventListener('DOMContentLoaded', () => {
    const find = id => document.querySelector(id);
    const parameters = command => [...document.querySelectorAll('[data-command]')]
        .filter(element => element.dataset.command === command);
    function panel(id) {
        const target = document.getElementById(id);
        if (target) target.classList.toggle('in');
    }
    document.querySelectorAll('[data-toggle="collapse"]').forEach(link => {
        link.addEventListener('click', event => {
            event.preventDefault();
            panel((link.dataset.target || link.getAttribute('href')).replace(/^#/, ''));
        });
    });
    document.querySelectorAll('[data-action="api-call"]').forEach(button => {
        button.addEventListener('click', async () => {
            const target = find(button.dataset.target);
            const base = document.getElementById(button.dataset.baseUrl).textContent;
            const url = new URL(base.replace(/^\/api\//, 'api/'), document.baseURI);
            for (const field of parameters(button.dataset.commandName)) {
                const value = field.multiple ? [...field.selectedOptions].map(option => option.value).join('|') : field.value;
                if (field.name && value && field.name !== value) url.searchParams.set(field.name, value);
            }
            if (find('#option-profile').checked) url.searchParams.set('profile', '1');
            const started = performance.now();
            button.disabled = true;
            try {
                const response = await fetch(url, { credentials: 'same-origin' });
                if (!response.ok) throw new Error(`HTTP ${response.status}: ${await response.text()}`);
                if ((response.headers.get('content-type') || '').startsWith('image/')) {
                    const image = new Image();
                    image.src = url.href;
                    image.alt = 'API image response';
                    target.replaceChildren(image);
                } else {
                    const body = await response.text();
                    let formatted;
                    try { formatted = JSON.stringify(JSON.parse(body), null, 4); } catch { formatted = body; }
                    target.textContent = find('#option-jsonp').checked ? `foo(${formatted});` : formatted;
                }
            } catch (error) {
                target.textContent = error.message;
            } finally {
                find(button.dataset.time).textContent = `${Math.round(performance.now() - started)}ms`;
                find(button.dataset.url).textContent = url.pathname + url.search + (find('#option-jsonp').checked ? '&jsonp=foo' : '');
                target.closest('.result-wrapper').classList.remove('hidden');
                button.disabled = false;
            }
        });
    });
    document.querySelectorAll('[data-action="clear-result"]').forEach(button => {
        button.addEventListener('click', () => {
            const target = find(button.dataset.target);
            target.textContent = '';
            target.closest('.result-wrapper').classList.add('hidden');
        });
    });
    function fill(select, values, label) {
        if (!select) return;
        select.classList.remove('hidden');
        while (select.options.length > 1) select.remove(1);
        values.forEach(value => select.add(new Option(label(value), value)));
    }
    document.querySelectorAll('[data-action="update-seasons"]').forEach(select => {
        select.addEventListener('change', () => {
            const fields = parameters(select.dataset.command);
            fill(fields.find(field => field.name === 'season'), Object.keys(episodes[select.value] || {}), season => Number(season) === 0 ? 'Specials' : `Season ${season}`);
        });
    });
    document.querySelectorAll('[data-action="update-episodes"]').forEach(select => {
        select.addEventListener('change', () => {
            const fields = parameters(select.dataset.command);
            const show = fields.find(field => field.name === 'indexerid')?.value;
            fill(fields.find(field => field.name === 'episode'), Object.values(episodes[show]?.[select.value] || {}), episode => `Episode ${episode}`);
        });
    });
    const search = find('#command-search');
    const choices = document.createElement('datalist');
    choices.id = 'command-choices';
    commands.forEach(command => choices.append(new Option(command, command)));
    search.after(choices);
    search.setAttribute('list', choices.id);
    search.closest('form').addEventListener('submit', event => event.preventDefault());
    search.addEventListener('change', () => {
        const target = document.getElementById(`command-${search.value.replaceAll('.', '-')}`);
        if (target) { target.classList.add('in'); target.scrollIntoView({ block: 'center' }); }
    });
});
