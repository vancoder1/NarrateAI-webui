// The book comes in parts of about a minute, so it plays while the rest is still being made
const REFRESH_SECONDS = 4;
const SAVE_SECONDS = 5;
const audio = new Audio();
let bookId = '';
let book = null;
let chapter = 0;
let part = 0;
// The end of what's made so far, plays on by itself when there is more
let isWaiting = false;
let isSeeking = false;
let savedAt = 0;

const find = (name) => element.querySelector(`[data-name="${name}"]`);
const parts = () => book.chapters[chapter].parts;
const sum = (list) => list.reduce((total, item) => total + item.seconds, 0);
const isMade = (item) => item.parts.length === item.count;
const chapterTime = () => sum(parts().slice(0, part)) + (parts()[part] ? audio.currentTime : 0);

function clock(seconds) {
    const total = Math.max(0, Math.floor(seconds));
    const minutes = String(Math.floor(total / 60) % 60).padStart(2, '0');
    const hours = Math.floor(total / 3600);
    return `${hours ? hours + ':' : ''}${minutes}:${String(total % 60).padStart(2, '0')}`;
}

function show() {
    const player = element.querySelector('.player');
    player.hidden = !book;
    if (!book) return;
    find('title').textContent = book.title;
    find('author').textContent = book.author;
    find('cover').hidden = !book.cover;
    if (book.cover && find('cover').getAttribute('src') !== book.cover) find('cover').src = book.cover;
    find('speed').value = String(audio.defaultPlaybackRate);
    showChapters();
    showTime();
}

function showChapters() {
    const items = book.chapters.map((item, number) => {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.chapter = number;
        button.disabled = !item.parts.length;
        if (number === chapter) button.setAttribute('aria-current', 'true');
        const title = document.createElement('span');
        title.textContent = item.title;
        const length = document.createElement('span');
        length.textContent = isMade(item) ? clock(sum(item.parts)) : item.parts.length ? 'being made' : 'not made yet';
        button.append(title, length);
        const row = document.createElement('li');
        row.append(button);
        return row;
    });
    // Redrawing would take the focus away from someone going through the list with the keyboard
    const focused = element.contains(document.activeElement) ? document.activeElement.dataset.chapter : undefined;
    find('chapters').replaceChildren(...items);
    if (focused !== undefined) find('chapters').querySelector(`[data-chapter="${focused}"]`)?.focus();
}

function showTime() {
    const length = sum(parts());
    if (!isSeeking) {
        find('seek').max = Math.max(1, Math.floor(length));
        find('seek').value = Math.floor(chapterTime());
        find('time').textContent = clock(chapterTime());
    }
    find('seek').setAttribute('aria-valuetext', `${clock(chapterTime())} of ${clock(length)}`);
    find('length').textContent = isMade(book.chapters[chapter]) ? clock(length) : `${clock(length)} so far`;
    const now = isWaiting ? 'Waiting for the next part...' : book.chapters[chapter].title;
    if (find('now').textContent !== now) find('now').textContent = now;
    element.querySelector('[data-do="play"]').textContent = audio.paused && !isWaiting ? 'Play' : 'Pause';
}

function goTo(newChapter, newPart, seconds, isPlaying) {
    chapter = newChapter;
    part = newPart;
    const item = parts()[part];
    isWaiting = !item && isPlaying;
    if (!item) {
        audio.pause();
        showChapters();
        showTime();
        return;
    }
    audio.src = item.url;
    audio.currentTime = seconds;
    if (isPlaying) play();
    showChapters();
    showTime();
}

function play() {
    audio.play().catch((error) => {
        // Going to another part before this one loaded, nothing is wrong
        if (error.name !== 'AbortError') find('now').textContent = "The browser can't play this part.";
    });
    if ('mediaSession' in navigator) {
        navigator.mediaSession.metadata = new MediaMetadata({
            title: book.chapters[chapter].title, artist: book.author, album: book.title,
            artwork: book.cover ? [{ src: new URL(book.cover, location.href).href }] : [],
        });
    }
}

function seek(seconds) {
    const isPlaying = !audio.paused || isWaiting;
    let left = Math.max(0, seconds);
    for (let number = 0; number < parts().length; number++) {
        const length = parts()[number].seconds;
        if (left < length) return goTo(chapter, number, left, isPlaying);
        left -= length;
    }
    playNext(isPlaying, parts().length - 1);
}

function playNext(isPlaying, last = part) {
    if (last + 1 < book.chapters[chapter].count) return goTo(chapter, last + 1, 0, isPlaying);
    if (chapter + 1 < book.chapters.length) return goTo(chapter + 1, 0, 0, isPlaying);
    audio.pause();
    showTime();
}

function save() {
    if (!book || !parts()[part]) return;
    savedAt = Date.now();
    server.save_place([bookId, chapter, part, audio.currentTime]);
}

async function load(id) {
    if (id === bookId) return;
    if (book) save();
    audio.pause();
    bookId = id;
    book = null;
    isWaiting = false;
    const loaded = id ? await server.playlist(id) : null;
    // Another book was picked in the meantime
    if (id !== bookId) return;
    book = loaded;
    if (book) goTo(book.place.chapter, book.place.part, book.place.seconds, false);
    show();
}

async function refresh() {
    if (!element.isConnected) {
        clearInterval(timer);
        audio.pause();
        return;
    }
    if (!book || book.chapters.every(isMade)) return;
    const id = bookId;
    const latest = await server.playlist(id);
    if (id !== bookId || !latest) return;
    const wasMade = Boolean(parts()[part]);
    book = latest;
    if (!wasMade && parts()[part]) return goTo(chapter, part, 0, isWaiting);
    showChapters();
    showTime();
}

const actions = {
    play: () => {
        if (isWaiting) isWaiting = false;
        else if (!audio.paused) audio.pause();
        else if (parts()[part]) play();
        else isWaiting = true;
        showTime();
    },
    back: () => seek(chapterTime() - 15),
    forward: () => seek(chapterTime() + 30),
    previous: () => goTo(chapterTime() > 5 || !chapter ? chapter : chapter - 1, 0, 0, !audio.paused || isWaiting),
    next: () => chapter + 1 < book.chapters.length && goTo(chapter + 1, 0, 0, !audio.paused || isWaiting),
};

element.addEventListener('click', (event) => {
    const button = event.target.closest('button');
    if (!book || !button) return;
    if (button.dataset.do) actions[button.dataset.do]();
    else if (button.dataset.chapter) goTo(Number(button.dataset.chapter), 0, 0, true);
});
element.addEventListener('input', (event) => {
    if (event.target.dataset.name !== 'seek') return;
    isSeeking = true;
    find('time').textContent = clock(event.target.value);
});
element.addEventListener('change', (event) => {
    if (event.target.dataset.name === 'seek') {
        isSeeking = false;
        seek(Number(event.target.value));
    } else if (event.target.dataset.name === 'speed') {
        audio.playbackRate = audio.defaultPlaybackRate = Number(event.target.value);
        localStorage.setItem('narrateai-speed', event.target.value);
    }
});
audio.addEventListener('ended', () => playNext(true));
audio.addEventListener('play', showTime);
audio.addEventListener('pause', () => { save(); if (book) showTime(); });
audio.addEventListener('timeupdate', () => {
    if (!book) return;
    showTime();
    if (!audio.paused && Date.now() - savedAt > SAVE_SECONDS * 1000) save();
});
if ('mediaSession' in navigator) {
    const keys = { play: 'play', pause: 'play', seekbackward: 'back', seekforward: 'forward', previoustrack: 'previous', nexttrack: 'next' };
    for (const [key, action] of Object.entries(keys)) navigator.mediaSession.setActionHandler(key, () => book && actions[action]());
}
audio.defaultPlaybackRate = Number(localStorage.getItem('narrateai-speed')) || 1;
const timer = setInterval(refresh, REFRESH_SECONDS * 1000);
watch('value', () => { load(props.value); show(); });
load(props.value);
