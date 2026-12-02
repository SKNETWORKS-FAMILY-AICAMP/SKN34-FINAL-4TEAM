import type { ImportSample } from '../../domain/usecases/LibraryUseCase'

/** 목업 IMPORT: 원고 가져오기 데모의 예시 소설과 가상 추출 결과 */
export const IMPORT_SAMPLE: ImportSample = {
  file: '춘향전_전문.txt', size: '286KB',
  cast: ['성춘향 · 퇴기 월매의 딸', '이몽룡 · 남원 부사의 아들', '변학도 · 새로 온 남원 부사', '월매 · 춘향의 어머니', '방자 · 몽룡의 몸종'],
  world: ['배경: 조선 숙종 대', '장소: 남원 광한루 · 오작교 · 한양', '규칙: 신분이 다른 혼인은 공식 인정되지 않는다', '규칙: 수청을 거부하면 처벌받는다'],
  events: ['1화 단옷날 광한루의 만남', '2화 백년가약과 이별', '3화 변학도의 수청 요구', '4화 암행어사 출두'],
}
