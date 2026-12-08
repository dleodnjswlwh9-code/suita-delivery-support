/* Common header date: display the current calendar date in Japan (Asia/Tokyo). */
(function () {
  'use strict';
  const dateElement = document.getElementById('japan-datetime');
  if (!dateElement) return;
  const formatter = new Intl.DateTimeFormat('ja-JP', {
    timeZone: 'Asia/Tokyo',
    year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short'
  });
  function updateDate() {
    const parts = Object.fromEntries(
      formatter.formatToParts(new Date()).filter(part => part.type !== 'literal')
        .map(part => [part.type, part.value])
    );
    dateElement.textContent = `${parts.year}年${Number(parts.month)}月${Number(parts.day)}日（${parts.weekday}）`;
    dateElement.dateTime = `${parts.year}-${parts.month}-${parts.day}`;
  }
  updateDate();
  window.setInterval(updateDate, 60000);
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden) updateDate();
  });
})();
