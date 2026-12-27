// Only public, canonical page views. Keep query strings and fragments out of reports.
(() => {
  const canonical = document.querySelector('link[rel="canonical"]')?.href;
  if (location.origin !== 'https://crown.jenny.media' || canonical !== location.origin + location.pathname) return;

  window.addEventListener('load', () => {
    window.va = window.va || function () { (window.vaq = window.vaq || []).push(arguments); };
    let recorded = false;
    window.va('beforeSend', event => {
      if (recorded || event.type !== 'pageview') return null;
      recorded = true;
      return { ...event, url: canonical };
    });
    const script = document.createElement('script');
    script.src = '/_vercel/insights/script.js';
    script.async = true;
    document.head.appendChild(script);
  }, { once: true });
})();
