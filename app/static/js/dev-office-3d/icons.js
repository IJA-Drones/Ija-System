const paths={
  back:'<path d="m15 5-7 7 7 7"/>',
  pin:'<path d="M20 10c0 5.2-8 12-8 12S4 15.2 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.8"/>',
  pinOff:'<path d="m3 3 18 18M8 3.1A8 8 0 0 1 20 10c0 1.4-.6 3-1.6 4.45M5 6a8 8 0 0 0-1 4c0 5.2 8 12 8 12s1.9-1.6 3.8-4M10 8.2a2.8 2.8 0 0 0 3.8 3.8"/>',
  island:'<path d="m3 7 5-2 8 3 5-2v13l-5 2-8-3-5 2zM8 5v13m8-10v13"/>',
  leaf:'<path d="M5 19C1 11 7 5 21 3c-1 13-5 18-14 15M3 21l11-11"/>',
  users:'<circle cx="9" cy="7" r="3.5"/><path d="M2 20v-2c0-5 14-5 14 0v2m0-16c4 0 5 6 0 7m3 4c2 1 3 2 3 5"/>',
  office:'<path d="M4 21V4h10v17M2 21h20M14 9h6v12M8 8h2m-2 4h2m-2 4h2"/>',
  drone:'<circle cx="5.5" cy="5.5" r="3.5"/><circle cx="18.5" cy="5.5" r="3.5"/><circle cx="5.5" cy="18.5" r="3.5"/><circle cx="18.5" cy="18.5" r="3.5"/><path d="m6 6 12 12M6 18 18 6"/><rect x="10" y="9" width="4" height="6" rx="1" fill="currentColor"/>',
  left:'<path d="M3 4v6h6M3 10a9 9 0 1 1 2 8"/>',
  right:'<path d="M21 4v6h-6m6 0a9 9 0 1 0-2 8"/>',
  plus:'<path d="M5 12h14M12 5v14"/>',minus:'<path d="M5 12h14"/>',
  full:'<path d="M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5"/>',
  exit:'<path d="M8 4v5H3m18 0h-5V4M3 15h5v5m8 0v-5h5"/>',
  close:'<path d="M6 6l12 12M6 18 18 6"/>',
  drag:'<path d="M12 5c-5 0-10 1.5-10 5s5 5 10 5 10-2 10-5c0-2-2-3-4-4m-9 6 3 3-3 3"/>',
  pause:'<path stroke-width="3.5" d="M8 5v14m8-14v14"/>',
  play:'<path d="m7 4 12 8-12 8z" fill="currentColor"/>'
};
export const icon=k=>'<svg aria-hidden="true" viewBox="0 0 24 24">'+paths[k]+'</svg>';
document.querySelectorAll('[data-icon]').forEach(n=>n.innerHTML=icon(n.dataset.icon));
