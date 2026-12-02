// @vitest-environment jsdom
// React/Hook 조립은 CI integration에서만 실행한다.
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { Provider } from 'react-redux'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, it, vi } from 'vitest'
import { createAppStore } from '../../../../app/store'
import { sessionActions } from '../../../shared/session/sessionSlice'
import { createFixtureDb } from '../../../../data/mock/fixtureDb'
import { InMemoryWorkRepository } from '../../../../data/mock/InMemoryRepositories'
import { ForkUseCase } from '../../../../domain/usecases/ForkUseCase'
import { useForkViewModel } from './useForkViewModel'

afterEach(()=>{cleanup();vi.restoreAllMocks()})
it('does not announce success or mutate the new screen after leaving a pending Fork form',async()=>{
  const uc=new ForkUseCase(new InMemoryWorkRepository(createFixtureDb()))
  let done:(result:{id:string})=>void=()=>{}
  vi.spyOn(uc,'startFork').mockImplementation(()=>new Promise(resolve=>{done=resolve}))
  const store=createAppStore({role:'user'})
  const wrapper=({children}:{children:ReactNode})=><Provider store={store}><MemoryRouter>{children}</MemoryRouter></Provider>
  const {result,unmount}=renderHook(()=>useForkViewModel('guunmong',2,uc),{wrapper})
  await waitFor(()=>expect(result.current.form?.work.id).toBe('guunmong'))
  const version=store.getState().session.dataVersion
  let pending:Promise<void>=Promise.resolve()
  act(()=>{pending=result.current.start()})
  unmount()
  await act(async()=>{done({id:'server-created'});await pending})
  expect(store.getState().session.dataVersion).toBe(version)
})
it('keeps input, reports a real failure and releases duplicate-submit protection',async()=>{
  const uc=new ForkUseCase(new InMemoryWorkRepository(createFixtureDb()))
  let reject:(error:Error)=>void=()=>{}
  const send=vi.spyOn(uc,'startFork').mockImplementationOnce(()=>new Promise((_done,fail)=>{reject=fail})).mockResolvedValue({error:'서버 거부'})
  const store=createAppStore({role:'user'})
  const wrapper=({children}:{children:ReactNode})=><Provider store={store}><MemoryRouter>{children}</MemoryRouter></Provider>
  const {result}=renderHook(()=>useForkViewModel('guunmong',2,uc),{wrapper})
  await waitFor(()=>expect(result.current.form?.work.id).toBe('guunmong'))
  act(()=>{result.current.setDir('다른 선택');result.current.setTitle('나의 포크')})
  let pending:Promise<void>=Promise.resolve()
  act(()=>{pending=result.current.start();void result.current.start()})
  expect(send).toHaveBeenCalledTimes(1)
  expect(result.current.submitting).toBe(true)
  await act(async()=>{reject(new Error('연결 실패'));await pending})
  expect(result.current.error).toBe('연결 실패')
  expect(result.current.dir).toBe('다른 선택')
  expect(result.current.title).toBe('나의 포크')
  expect(result.current.submitting).toBe(false)
  await act(async()=>{await result.current.start()})
  expect(send).toHaveBeenCalledTimes(2)
  expect(result.current.error).toBe('서버 거부')
})
it('keeps the form and only reloads the episode preview when a different episode is picked',async()=>{
  const uc=new ForkUseCase(new InMemoryWorkRepository(createFixtureDb()))
  const outline=vi.spyOn(uc,'forkOutline')
  const preview=vi.spyOn(uc,'forkPreview')
  const store=createAppStore({role:'user'})
  const wrapper=({children}:{children:ReactNode})=><Provider store={store}><MemoryRouter>{children}</MemoryRouter></Provider>
  const {result}=renderHook(()=>useForkViewModel('guunmong',2,uc),{wrapper})
  await waitFor(()=>expect(result.current.at).toBe(2))
  const listed=outline.mock.calls.length
  act(()=>{result.current.pick(3)})
  await waitFor(()=>expect(result.current.at).toBe(3))
  expect(outline).toHaveBeenCalledTimes(listed)
  expect(preview).not.toHaveBeenCalled()
})
it('재조회 때 고른 회차가 허용 목록에 없으면 기준 회차로 돌아간다', async () => {
  const uc = new ForkUseCase(new InMemoryWorkRepository(createFixtureDb()))
  const outline = uc.forkOutline.bind(uc)
  let allowed = [2, 3, 4]
  vi.spyOn(uc, 'forkOutline').mockImplementation(async (id, at) => {
    const form = await outline(id, at)
    if (form) form.forkList = allowed
    return form
  })
  const store = createAppStore({ role: 'user' })
  const wrapper = ({ children }: { children: ReactNode }) => <Provider store={store}><MemoryRouter>{children}</MemoryRouter></Provider>
  const { result } = renderHook(() => useForkViewModel('guunmong', 2, uc), { wrapper })
  await waitFor(() => expect(result.current.at).toBe(2))
  act(() => { result.current.pick(4) })
  expect(result.current.at).toBe(4)
  allowed = [2, 3]
  act(() => { store.dispatch(sessionActions.dataChanged()) })
  await waitFor(() => expect(result.current.at).toBe(2))
})
