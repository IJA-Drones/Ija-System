(() => {
  const gallery = document.querySelector('[data-maintenance-gallery]');
  if (!gallery) return;

  const emptyMessage = gallery.querySelector('[data-empty-gallery]');
  for (const link of gallery.querySelectorAll('a')) {
    const image = link.querySelector('img');
    const removeUnavailablePhoto = () => {
      link.remove();
      if (emptyMessage && !gallery.querySelector('a')) emptyMessage.hidden = false;
    };
    image.addEventListener('error', removeUnavailablePhoto, { once: true });
    if (image.complete && image.naturalWidth === 0) removeUnavailablePhoto();
  }
})();
