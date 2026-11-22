import { useEffect, useMemo, useRef, useState } from 'react'
import { api, API_KEYS, keyFor } from './api'
import type { ChatResponse, ConversationMessage, Me } from './types'
import './App.css'

type KeyChoice = keyof typeof API_KEYS

interface Message {
  id: string
  role: 'user' | 'assistant'
  text: string
  response?: ChatResponse
  error?: string
  retryQuestion?: string
  pending?: boolean
}

interface Conversation {
  id: string
  sessionId: string | null
  title: string
  messages: Message[]
}

const SUGGESTIONS = [
  'How many employees are there?',
  'What does the annual leave policy say?',
  'Which certifications expire soon?',
  'Generate a full HR report',
]

const ROUTE_LABELS: Record<string, string> = {
  structured: 'Employee data',
  policy: 'Policy knowledge',
  hybrid: 'Data + policy',
  report: 'Full report',
}

const AGENT_LABELS: Record<string, string> = {
  structured: 'Employee data',
  certifications: 'Certifications',
  policy: 'Policy retrieval',
  report: 'Report builder',
}

function uid(): string {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`
}

function newConversation(): Conversation {
  return { id: uid(), sessionId: null, title: 'New chat', messages: [] }
}

function toMessage(item: ConversationMessage): Message {
  return { id: item.id, role: item.role, text: item.content }
}

function failureMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

function AssistantMessage({ message, onRetry }: { message: Message; onRetry: () => void }) {
  const response = message.response
  return (
    <div className="msg assistant">
      <div className="avatar" aria-hidden="true">
        ✦
      </div>
      <div className="msg-body">
        {message.pending ? (
          <div className="typing" aria-label="Thinking">
            <span />
            <span />
            <span />
          </div>
        ) : message.error ? (
          <div className="msg-error">
            <p>{message.error}</p>
            {message.retryQuestion && (
              <button type="button" className="ghost" onClick={onRetry}>
                Retry
              </button>
            )}
          </div>
        ) : (
          <>
            {message.text && <div className="answer-text">{message.text}</div>}
            {response && (
              <>
                <div className="routing">
                  <span className="route-source">Supervisor</span>
                  {(response.steps ?? []).length > 0 ? (
                    <>
                      {response.steps.map((step, index) => (
                        <span className="route-chain" key={`${step.step}-${index}`}>
                          <span className="route-arrow">→</span>
                          <span className="route-target">
                            {AGENT_LABELS[step.agent] ?? step.agent}
                          </span>
                          <span className="route-arrow">→</span>
                          <span className="route-source">Supervisor</span>
                        </span>
                      ))}
                      <span className="route-arrow">→</span>
                      <span className="route-source">Answer</span>
                    </>
                  ) : (
                    <>
                      <span className="route-arrow">→</span>
                      <span className="route-target">
                        {ROUTE_LABELS[response.route] ?? response.route}
                      </span>
                    </>
                  )}
                  {response.degraded && <span className="degraded">degraded</span>}
                </div>
                {response.citations.length > 0 && (
                  <details className="details">
                    <summary>Sources ({response.citations.length})</summary>
                    <div className="source-list">
                      {response.citations.map((citation, index) => (
                        <div className="source" key={`${citation.policy_id}-${index}`}>
                          <div className="source-heading">
                            <strong>{citation.title}</strong>
                            <span className="muted">{citation.category}</span>
                          </div>
                          <p>{citation.excerpt}</p>
                        </div>
                      ))}
                    </div>
                  </details>
                )}
                {response.data != null && (
                  <details className="details">
                    <summary>Data used</summary>
                    <pre className="data">{JSON.stringify(response.data, null, 2)}</pre>
                  </details>
                )}
              </>
            )}
          </>
        )}
      </div>
    </div>
  )
}

function EmptyState({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <div className="empty-state">
      <div className="empty-mark" aria-hidden="true">
        ✦
      </div>
      <h2>How can I help with HR today?</h2>
      <p>
        Ask about employees, policies or certifications. The supervisor picks the right specialist
        for each question.
      </p>
      <div className="suggestions">
        {SUGGESTIONS.map((prompt) => (
          <button type="button" key={prompt} onClick={() => onPick(prompt)}>
            {prompt}
          </button>
        ))}
      </div>
    </div>
  )
}

export default function App() {
  const [keyChoice, setKeyChoice] = useState<KeyChoice>('viewer')
  const apiKey = keyFor(keyChoice)
  const [conversations, setConversations] = useState<Conversation[]>(() => [newConversation()])
  const [activeId, setActiveId] = useState<string | null>(null)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [status, setStatus] = useState('checking…')
  const [me, setMe] = useState<Me | null>(null)
  const [connectionError, setConnectionError] = useState<string | null>(null)

  const active = useMemo(
    () => conversations.find((conversation) => conversation.id === activeId) ?? conversations[0],
    [conversations, activeId],
  )
  const bottomRef = useRef<HTMLDivElement>(null)
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    let current = true
    Promise.all([api.health(apiKey), api.me(apiKey)])
      .then(([health, identity]) => {
        if (current) {
          setStatus(health.status)
          setMe(identity)
          setConnectionError(null)
        }
      })
      .catch((cause: unknown) => {
        if (current) {
          setStatus('offline')
          setMe(null)
          setConnectionError(failureMessage(cause))
        }
      })
    return () => {
      current = false
    }
  }, [apiKey])

  useEffect(() => {
    let current = true
    api
      .conversations(apiKey)
      .then((list) => {
        if (!current) return
        const stored = list.items.map((item) => ({
          id: item.id,
          sessionId: item.id,
          title: item.title,
          messages: [],
        }))
        setConversations([...stored, newConversation()])
        setActiveId(stored[0]?.id ?? null)
      })
      .catch(() => {
        if (current) setConversations([newConversation()])
      })
    return () => {
      current = false
    }
  }, [apiKey])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [active.id, active.messages.length])

  useEffect(() => {
    const element = textareaRef.current
    if (!element) return
    element.style.height = 'auto'
    element.style.height = `${Math.min(element.scrollHeight, 200)}px`
  }, [draft])

  async function runQuestion(conversationId: string, pendingId: string, question: string) {
    setSending(true)
    try {
      const sessionId = conversations.find((item) => item.id === conversationId)?.sessionId
      const response = await api.chat(apiKey, question, sessionId ?? undefined)
      setConversations((previous) =>
        previous.map((conversation) =>
          conversation.id === conversationId
            ? {
                ...conversation,
                sessionId: conversation.sessionId ?? response.session_id,
                messages: conversation.messages.map((message) =>
                  message.id === pendingId
                    ? {
                        id: pendingId,
                        role: 'assistant' as const,
                        text: response.answer,
                        response,
                      }
                    : message,
                ),
              }
            : conversation,
        ),
      )
    } catch (cause) {
      setConversations((previous) =>
        previous.map((conversation) =>
          conversation.id === conversationId
            ? {
                ...conversation,
                messages: conversation.messages.map((message) =>
                  message.id === pendingId
                    ? {
                        ...message,
                        pending: false,
                        error: failureMessage(cause),
                        retryQuestion: question,
                      }
                    : message,
                ),
              }
            : conversation,
        ),
      )
    } finally {
      setSending(false)
    }
  }

  function sendQuestion(value: string) {
    const question = value.trim()
    if (question.length < 3 || sending) return
    const conversationId = active.id
    const pendingId = uid()
    setConversations((previous) =>
      previous.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              title:
                conversation.messages.length === 0 ? question.slice(0, 48) : conversation.title,
              messages: [
                ...conversation.messages,
                { id: uid(), role: 'user' as const, text: question },
                {
                  id: pendingId,
                  role: 'assistant' as const,
                  text: '',
                  pending: true,
                  retryQuestion: question,
                },
              ],
            }
          : conversation,
      ),
    )
    setDraft('')
    void runQuestion(conversationId, pendingId, question)
  }

  function retry(message: Message) {
    if (!message.retryQuestion || sending) return
    const conversationId = active.id
    setConversations((previous) =>
      previous.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              messages: conversation.messages.map((item) =>
                item.id === message.id
                  ? { ...item, pending: true, error: undefined, text: '' }
                  : item,
              ),
            }
          : conversation,
      ),
    )
    void runQuestion(conversationId, message.id, message.retryQuestion)
  }

  function startNewChat() {
    const conversation = newConversation()
    setConversations((previous) => [conversation, ...previous])
    setActiveId(conversation.id)
    setDraft('')
    setSidebarOpen(false)
  }

  async function selectConversation(conversation: Conversation) {
    setActiveId(conversation.id)
    setSidebarOpen(false)
    if (!conversation.sessionId || conversation.messages.length > 0) return
    try {
      const history = await api.messages(apiKey, conversation.sessionId)
      setConversations((previous) =>
        previous.map((item) =>
          item.id === conversation.id
            ? { ...item, title: history.title, messages: history.messages.map(toMessage) }
            : item,
        ),
      )
    } catch (cause) {
      setConnectionError(failureMessage(cause))
    }
  }

  function removeConversation(conversation: Conversation) {
    const id = conversation.id
    if (conversation.sessionId) {
      void api.deleteConversation(apiKey, conversation.sessionId).catch(() => undefined)
    }
    setConversations((previous) => {
      const remaining = previous.filter((item) => item.id !== id)
      return remaining.length > 0 ? remaining : [newConversation()]
    })
    if (activeId === id) setActiveId(null)
  }

  return (
    <div className="chat-app">
      {sidebarOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          aria-label="Close sidebar"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      <aside className={`sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">
            ✦
          </span>
          <span>HR Assistant</span>
        </div>

        <button type="button" className="new-chat" onClick={startNewChat}>
          <span aria-hidden="true">＋</span> New chat
        </button>

        <div className="conversation-list">
          <p className="sidebar-heading">Recent</p>
          {conversations.map((conversation) => (
            <div
              className={`conversation ${conversation.id === active.id ? 'active' : ''}`}
              key={conversation.id}
            >
              <button
                type="button"
                className="conversation-select"
                onClick={() => void selectConversation(conversation)}
              >
                <span className="conversation-title">{conversation.title}</span>
              </button>
              <button
                type="button"
                className="conversation-delete"
                aria-label="Delete chat"
                onClick={() => removeConversation(conversation)}
              >
                ×
              </button>
            </div>
          ))}
        </div>

        <div className="sidebar-footer">
          <span className={`status ${status === 'ok' ? 'online' : 'offline'}`}>
            <i />
            {status === 'ok' ? 'API connected' : status === 'checking…' ? 'Connecting…' : 'API offline'}
          </span>
          {me && (
            <span className="muted">
              {me.role} · {me.tenant}
            </span>
          )}
          <label className="key-select">
            API key
            <select
              value={keyChoice}
              onChange={(event) => setKeyChoice(event.target.value as KeyChoice)}
            >
              <option value="viewer">viewer</option>
              <option value="admin">admin</option>
            </select>
          </label>
        </div>
      </aside>

      <main className="chat-main">
        <header className="chat-header">
          <button
            type="button"
            className="menu-button"
            aria-label="Toggle sidebar"
            onClick={() => setSidebarOpen((open) => !open)}
          >
            ☰
          </button>
          <div className="chat-header-title">
            <h1>{active.title}</h1>
            <p>Supervisor-first routing · delegates to specialist agents when needed</p>
          </div>
          <span className="model-pill">HR Assistant</span>
        </header>

        {connectionError && <div className="connection-banner">{connectionError}</div>}

        <div className="messages">
          {active.messages.length === 0 ? (
            <EmptyState onPick={sendQuestion} />
          ) : (
            active.messages.map((message) =>
              message.role === 'user' ? (
                <div className="msg user" key={message.id}>
                  <div className="bubble">{message.text}</div>
                </div>
              ) : (
                <AssistantMessage key={message.id} message={message} onRetry={() => retry(message)} />
              ),
            )
          )}
          <div ref={bottomRef} />
        </div>

        <div className="composer-area">
          <form
            className="composer"
            onSubmit={(event) => {
              event.preventDefault()
              sendQuestion(draft)
            }}
          >
            <textarea
              ref={textareaRef}
              value={draft}
              rows={1}
              placeholder="Message HR Assistant…"
              aria-label="Message"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  sendQuestion(draft)
                }
              }}
            />
            <button
              type="submit"
              className="send-button"
              aria-label="Send message"
              disabled={sending || draft.trim().length < 3}
            >
              ➤
            </button>
          </form>
          <p className="composer-note">
            HR questions only · Enter to send · Shift+Enter for a new line
          </p>
        </div>
      </main>
    </div>
  )
}
