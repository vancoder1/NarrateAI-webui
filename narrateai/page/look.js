const system = matchMedia('(prefers-color-scheme: dark)');

function apply() {
    const look = props.options;
    const isDark = look.page === 'dark' || (look.page === 'auto' && system.matches);
    document.body.classList.toggle('dark', isDark);
    document.body.dataset.page = look.page;
    document.body.dataset.accent = look.accent;
    document.body.dataset.font = look.font;
    document.body.style.setProperty('--page-size', look.size / 100);
    document.body.style.setProperty('--page-width', `${look.width}px`);
    document.body.style.setProperty('--cover-width', `${look.covers}px`);
}

system.addEventListener('change', apply);
watch('options', apply);
apply();
