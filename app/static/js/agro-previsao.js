(() => {
  const panel = document.querySelector('[data-agro-weather]');
  if (!panel) return;
  const location = panel.querySelector('[data-weather-location]');
  const body = panel.querySelector('[data-weather-body]');
  const retry = panel.querySelector('[data-weather-retry]');
  let currentRequest;

  async function updateForecast() {
    currentRequest?.abort();
    const request = new AbortController();
    currentRequest = request;
    retry.hidden = true;
    body.textContent = 'Carregando previsão…';
    body.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(location.value, { signal: request.signal, redirect: 'error' });
      if (!response.ok || response.headers.get('X-Agro-Previsao') !== '1') {
        throw new Error('forecast_unavailable');
      }
      const html = await response.text();
      if (currentRequest === request) body.innerHTML = html;
    } catch (error) {
      if (currentRequest !== request) return;
      body.textContent = 'Previsão indisponível para este município no momento.';
      retry.hidden = false;
    } finally {
      if (currentRequest === request) body.setAttribute('aria-busy', 'false');
    }
  }

  location.addEventListener('change', updateForecast);
  retry.addEventListener('click', updateForecast);
  updateForecast();
})();
