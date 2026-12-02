import { useEffect } from 'react';

// 휴대폰에서는 표를 카드 목록으로 보여 준다 (company.css 의 '표 → 카드'). 그러려면 칸마다 머리글 이름이 필요해서
// 화면의 모든 table.tbl 에 칸 이름을 data-label 로 달아 둔다. 표가 새로 그려져도 따라간다. 글자·구조는 건드리지 않는다.
function label(table: HTMLTableElement) {
  const heads = [...table.querySelectorAll('thead th')].map((th) => (th.textContent ?? '').trim());
  if (!heads.length) return;
  table.querySelectorAll('tbody tr').forEach((tr) => {
    [...tr.children].forEach((td, i) => {
      if (td instanceof HTMLElement && td.dataset.label !== (heads[i] ?? '')) td.dataset.label = heads[i] ?? '';
    });
  });
}

export function useCardTables() {
  useEffect(() => {
    const run = () => document.querySelectorAll<HTMLTableElement>('table.tbl').forEach(label);
    run();
    let t = 0;
    const mo = new MutationObserver(() => {
      cancelAnimationFrame(t);
      t = requestAnimationFrame(run);
    });
    mo.observe(document.getElementById('root') ?? document.body, { childList: true, subtree: true });
    return () => {
      mo.disconnect();
      cancelAnimationFrame(t);
    };
  }, []);
}
