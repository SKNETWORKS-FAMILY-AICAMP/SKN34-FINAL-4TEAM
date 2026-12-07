import { Fragment, useId, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'

import { appContainer } from '../../../../app/appContainer'
import { LINE, searchWiki, type Doc, type ReaderWorldCards, type WikiCat } from '../../../../domain/entities/wiki'
import type { Work } from '../../../../domain/entities/work'
import { CardMarkdown, type CardLinkRender } from '../../../shared/CardMarkdown'
import { PublicCardImage } from '../../../shared/PublicCardImage'
import { splitCardSections } from '../../../shared/cardSections'
import { Go } from '../../../shared/Go'
import { Jump } from '../../../shared/Jump'
import { jumpTo } from '../../../shared/jumpTo'
import { relationAnchor, relationHistoryLine, relationNote } from '../../../shared/relationParagraph'
import { useAsyncData } from '../../../shared/useAsyncData'
import { worldCardWiki } from '../viewmodel/worldCardWiki'
import './publicWiki.css'

const docAnchor = (d: Pick<Doc, 'id'>) => 'doc-' + d.id

/** 나무위키 정보 상자: 분류 색 띠 아래 이름, 연결된 세계관 카드는 대표 이미지(읽지 못하면 감춘다), 이어서 별칭·첫 등장·공개된 속성을 표로 보인다. */
function InfoBox({ doc, cat }: { doc: Doc; cat: WikiCat }) {
  const rows: [string, string][] = [['분류', cat.n]]
  if (doc.alias.length) rows.push(['별칭', doc.alias.join(', ')])
  if (doc.ep != null) rows.push(['회차', `${doc.ep}화${doc.line ? ` · ${LINE[doc.line] ?? doc.line}` : ''}`])
  rows.push(...Object.entries(doc.props))
  return (
    <table className="nw-info" style={{ '--cat': cat.c } as CSSProperties}>
      <caption>{doc.t}</caption>
      <tbody>
        {doc.cardImage && <tr className="nw-info-image"><td colSpan={2}><PublicCardImage src={doc.cardImage} title={doc.t} /></td></tr>}
        {rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}
      </tbody>
    </table>
  )
}

/**
 * 문서 본문. 연결된 세계관의 설정 카드(마크다운)는 공개 카드 페이지와 같은 규칙(`splitCardSections`)으로 `#`·`##`·`###` 제목 문단을 나눠 문서 제목(h3) 아래 소제목(h4)으로 그리고,
 * 첫머리 글(첫 제목 앞, 제목 없음)에는 소제목을 달지 않는다. 기존 작품 위키 문서는 글자 그대로 둔다.
 */
function DocBody({ doc, cardLink }: { doc: Doc; cardLink: CardLinkRender }) {
  if (!doc.body) return <p className="nw-empty">아직 설명이 공개되지 않았어요.</p>
  if (!doc.markdown) return <p>{doc.body}</p>
  return splitCardSections(doc.body).map(({ title, body }, i) => (
    <Fragment key={i}>{title && <h4>{title}</h4>}<CardMarkdown text={body} cardLink={cardLink} /></Fragment>
  ))
}

/**
 * 문서 한 건. 링크는 검색 결과와 관계없이 서버가 공개한 원래 문서 목록에서 찾는다.
 * 연결된 세계관의 관계(DEC-54)는 focused 문서에만 `상대 — 관계명` 소제목(h4)·관계 설명·받는 쪽 링크로 보이고, 다른 문서는 '이 설정의 연결 보기'로 그 카드만 조회한다.
 * 기존 작품 위키의 연결은 '연결' 줄(상대 이름과 라벨)이다.
 */
function Article({ doc, cat, no, docs, onJump, focused, onShowLinks, linksLoading, linksFailed, onRetryLinks }: {
  doc: Doc; cat: WikiCat; no: string; docs: Doc[]; onJump: typeof jumpTo
  focused?: boolean; onShowLinks?: () => void; linksLoading?: boolean; linksFailed?: boolean; onRetryLinks?: () => void
}) {
  const byName = (n: string) => docs.find((d) => d.t === n)
  const linked = (doc.links ?? []).flatMap((l) => { const to = docs.find((d) => d.id === l.to); return to ? [{ ...l, to }] : [] })
  const relations = linked.flatMap(({ to, k, relation }) => (relation ? [{ to, k, relation }] : []))
  const paragraphs = relations.filter(({ relation }) => relation.paragraph)
  const received = relations.filter(({ relation }) => !relation.paragraph)
  const plain = linked.filter(({ relation }) => !relation)
  const showLinks = !onShowLinks || focused
  // 본문과 관계 설명의 설정 링크(DEC-53)는 같은 위키 안 그 카드의 문서로 건너가고, 위키에 없는 카드(서버가 거른 카드)는 글자만 보인다.
  const cardLink: CardLinkRender = (id, label) => (docs.some((d) => d.id === id) ? <Jump to={docAnchor({ id })} onJump={onJump}>{label}</Jump> : undefined)
  return (
    <div className="nw-doc" id={docAnchor(doc)} tabIndex={-1}>
      <h3><Jump to="nw-toc" className="nw-no" describedBy="nw-back">{no}</Jump> {doc.t}</h3>
      <InfoBox doc={doc} cat={cat} />
      <DocBody doc={doc} cardLink={cardLink} />
      {!!doc.knowledge?.length && (
        <><h4>알려진 사실</h4><ul>{doc.knowledge.map((k, i) => <li key={i}>{k.text}{k.publicAt != null && <small> ({k.publicAt}화 공개)</small>}</li>)}</ul></>
      )}
      {!!doc.who?.length && (
        <p className="nw-rel"><b>등장</b> {doc.who.map((n, i) => { const d = byName(n); return <span key={n}>{i > 0 && ', '}{d ? <Jump to={docAnchor(d)} onJump={onJump}>{n}</Jump> : n}</span> })}</p>
      )}
      {onShowLinks && !focused && <p className="nw-rel"><button type="button" className="btn sm" onClick={onShowLinks}>이 설정의 연결 보기</button></p>}
      {focused && linksLoading && <p role="status" className="nw-empty">이 설정의 연결을 불러오고 있어요…</p>}
      {focused && linksFailed && (
        <p role="alert" className="nw-empty">설정 사이의 연결을 불러오지 못했어요. <button type="button" onClick={onRetryLinks}>다시 시도</button></p>
      )}
      {showLinks && paragraphs.map(({ to, k, relation }) => {
        const note = relationNote(relation), history = relationHistoryLine(relation.category, relation.history)
        return (
          <div key={relation.id} className="nw-relsec" id={relationAnchor(doc.id, relation.id)} tabIndex={-1}>
            <h4><Jump to={docAnchor(to)} onJump={onJump}>{to.t}</Jump>{k && ` — ${k}`}{note && <>{' '}<small>{note}</small></>}</h4>
            {history && <p className="nw-relhist">{history}</p>}
            {relation.body && <CardMarkdown text={relation.body} cardLink={cardLink} />}
          </div>
        )
      })}
      {showLinks && received.length > 0 && (
        <p className="nw-rel"><b>이 설정을 가리키는 관계</b> {received.map(({ to, k, relation }, i) => (
          <span key={relation.id}>{i > 0 && ', '}<Jump to={relationAnchor(to.id, relation.id)} flash onJump={onJump}>{to.t}{k && `(${k})`}</Jump></span>
        ))}</p>
      )}
      {showLinks && plain.length > 0 && (
        <p className="nw-rel"><b>연결</b> {plain.map(({ to, k }, i) => <span key={i}>{i > 0 && ', '}<Jump to={docAnchor(to)} onJump={onJump}>{to.t}</Jump>{k && ` (${k})`}</span>)}</p>
      )}
    </div>
  )
}

/**
 * U45 설정 위키 본문. 검색은 서버가 [upto]회차까지 공개한 문서에서만 하고, 같은 결과로 목차와 본문을 그린다.
 * [worldCards]가 있으면 목차·본문 점프로 연 문서의 관계만 따로 받아 합치고, 로딩·실패·unavailable을 본문에서 알린다.
 */
export function PublicWikiArticle({ work, upto, worldCards }: { work: Work; upto: number; worldCards?: ReaderWorldCards | null }) {
  const heading = useId()
  const searchId = useId()
  const [query, setQuery] = useState('')
  const [focused, setFocused] = useState<string | undefined>(() => {
    const hash = typeof window !== 'undefined' ? window.location.hash : ''
    return hash.startsWith('#doc-') ? hash.slice(5) : undefined
  })
  const pendingJump = useRef<Parameters<typeof jumpTo>>(undefined)
  const active = !!worldCards?.worldId && !!focused && worldCards.cards.some((card) => card.id === focused)
  const relations = useAsyncData((signal) => (active && worldCards && focused
    ? appContainer.resolve('readingUseCase').linkedWorldCardRelationships(worldCards.workId, focused, worldCards.upto, signal)
    : Promise.resolve(undefined)), [worldCards?.workId, worldCards?.upto, focused, active])
  const wiki = useMemo(() => {
    if (!worldCards) return work.wiki
    return worldCardWiki({ ...worldCards, relationships: relations.data?.relationships ?? [] })
  }, [worldCards, relations.data, work.wiki])
  const docs = wiki?.docs ?? []
  const { groups, searching, hasDocuments, count } = searchWiki(wiki, query)
  useLayoutEffect(() => {
    if (searching || !pendingJump.current) return
    const target = pendingJump.current
    pendingJump.current = undefined
    jumpTo(...target)
  }, [searching])
  const jump: typeof jumpTo = (to, flash) => {
    if (to.startsWith('doc-')) setFocused(to.slice(4))
    if (searching && !document.getElementById(to)) {
      pendingJump.current = [to, flash]
      setQuery('')
    } else jumpTo(to, flash)
  }
  const relationsLoading = active && (relations.isLoading || (!relations.data && !relations.isError))
  const relationsFailed = active && (relations.isError || relations.data?.relationshipStatus === 'unavailable')
  return (
    <article className="tcard nw" aria-labelledby={heading}>
      <p className="nw-cat"><b>분류</b><Go to={`/work/${work.id}`}>{work.title}</Go></p>
      <header className="nw-head">
        <h1 id={heading}>{work.title}<span>/설정 위키</span></h1>
        {upto > 0 && <p>{upto}화까지 공개된 설정만 보여요.</p>}
      </header>
      <div className="nw-search">
        <label className="sr-only" htmlFor={searchId}>설정 검색</label>
        <input className="inp" id={searchId} type="search" value={query} placeholder="제목·별칭·태그·본문 검색"
          onChange={(event) => setQuery(event.target.value)} />
        <p role="status">{searching && hasDocuments ? `검색 결과 ${count}개` : ''}</p>
      </div>
      {groups.length === 0 ? <p className="nw-empty">{hasDocuments ? '검색 결과가 없어요.' : '공개된 설정이 없어요.'}</p> : (
        <>
          {/* 문서 번호 링크의 목적 설명. 제목 이름(1.1. 리안)을 흐리지 않도록 aria-label 대신 설명으로 붙인다. */}
          <span id="nw-back" hidden>목차로 돌아가기</span>
          <nav className="nw-toc" id="nw-toc" tabIndex={-1} aria-label="목차">
            <b>목차</b>
            <ol>{groups.map(({ cat, list }, i) => (
              <li key={cat.id}><Jump to={`nw-s-${cat.id}`} onJump={jump}><span className="nw-no">{i + 1}.</span> {cat.n}</Jump>
                <ol>{list.map((d, j) => <li key={d.id}><Jump to={docAnchor(d)} onJump={jump}><span className="nw-no">{i + 1}.{j + 1}.</span> {d.t}</Jump></li>)}</ol>
              </li>
            ))}</ol>
          </nav>
          {groups.map(({ cat, list }, i) => (
            <details key={cat.id} className="nw-sec" open>
              <summary id={`nw-s-${cat.id}`}><h2><span className="nw-no">{i + 1}.</span> {cat.n}</h2></summary>
              {list.map((d, j) => {
                const on = focused === d.id
                return (
                  <Article key={d.id} doc={d} cat={cat} no={`${i + 1}.${j + 1}.`} docs={docs} onJump={jump}
                    focused={on}
                    onShowLinks={worldCards ? () => setFocused(d.id) : undefined}
                    linksLoading={on ? relationsLoading : undefined}
                    linksFailed={on ? relationsFailed : undefined}
                    onRetryLinks={on ? relations.retry : undefined} />
                )
              })}
            </details>
          ))}
        </>
      )}
    </article>
  )
}
