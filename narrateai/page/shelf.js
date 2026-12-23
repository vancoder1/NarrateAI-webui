element.addEventListener('click', (event) => {
    const book = event.target.closest('[data-book]');
    if (book) trigger('open', { book: book.dataset.book });
});
