(() => {
  const notice = document.querySelector('.mobile-responsive-notice');
  if (!notice) return;
  const mobile = matchMedia('(max-width: 760px)');
  const icon = notice.querySelector('.mobile-notice-icon');
  let decorated = false;
  function decorate() {
    if (mobile.matches && !decorated && window.faroAppleEmoji) {
      decorated = true;
      window.faroAppleEmoji(icon, '🚧');
    }
  }
  decorate();
  mobile.addEventListener('change', decorate);
  notice.querySelector('button').addEventListener('click', () => { notice.hidden = true; });
})();
