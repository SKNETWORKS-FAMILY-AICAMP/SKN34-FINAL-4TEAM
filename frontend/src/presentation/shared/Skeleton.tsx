import './skeleton.css'

/**
 * 카드 격자·가로 선반이 DB 응답을 기다리는 동안 회색 자리표시를 그린다. 기존 격자 클래스(`grid6`·`shelf .row`·`rgrid`) 안에
 * 그대로 들어가 카드 크기·간격을 그대로 쓰므로 결과가 와도 레이아웃이 튀지 않는다
 * (`.sk`는 카드와 같은 폭·표지 비율을 갖는다). 셔머는 `prefers-reduced-motion: reduce`에서 멈춘다(전역 규칙과 함께).
 *
 * 접근성: 컨테이너가 `role="status"`라 화면 밖 글자(`label`)만 읽히고, 줄·표지 상자는 `aria-hidden`이다.
 */
export function SkeletonCards({ count, label, className }: { count: number; label: string; className?: string }) {
  return (
    <div className={className ? `sk-cards ${className}` : 'sk-cards'} role="status" aria-busy="true">
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, i) => (
        <div className="sk" key={i} aria-hidden="true">
          <div className="sk-art" />
          <div className="sk-line" />
          <div className="sk-line sk-line-short" />
        </div>
      ))}
    </div>
  )
}
