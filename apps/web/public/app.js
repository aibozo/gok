const API = (path) => `http://localhost:8000${path}`;

const elements = {
  conversationList: document.getElementById('conversationList'),
  newChat: document.getElementById('newChat'),
  sessionTitle: document.getElementById('sessionTitle'),
  fileInput: document.getElementById('fileInput'),
  fileList: document.getElementById('fileList'),
  messages: document.getElementById('messages'),
  composer: document.getElementById('composer'),
  input: document.getElementById('input'),
  sendBtn: document.querySelector('#composer button'),
  useSearch: document.getElementById('useSearch'),
  modeResearch: document.getElementById('modeResearch'),
  modeDiscuss: document.getElementById('modeDiscuss'),
  graphView: document.getElementById('graphView'),
  graphSummary: document.getElementById('graphSummary'),
  graphEmpty: document.getElementById('graphEmpty'),
  refreshGraph: document.getElementById('refreshGraph'),
  graphFilter: document.getElementById('graphFilter'),
  graphSearch: document.getElementById('graphSearch'),
  metricsPanel: document.getElementById('metricsPanel'),
  metricsSummary: document.getElementById('metricsSummary'),
  metricsGap: document.getElementById('metricGapFollowups'),
  metricsDuplicates: document.getElementById('metricDuplicates'),
  metricsCache: document.getElementById('metricCache'),
  metricsHistory: document.getElementById('metricsHistory'),
  metricsClear: document.getElementById('metricsClear'),
  metricsChart: document.getElementById('metricsChart'),
  metricsToggle: document.getElementById('metricsToggle'),
  metricsDetails: document.getElementById('metricsDetails'),
  goalPanel: document.getElementById('goalPanel'),
  goalSummary: document.getElementById('goalSummary'),
  goalList: document.getElementById('goalList'),
  goalStatus: document.getElementById('goalStatus'),
  graphSelect: document.getElementById('graphSelect'),
  iterationInput: document.getElementById('iterationInput'),
  collapseSidebar: document.getElementById('collapseSidebar'),
  layoutToggle: document.getElementById('layoutToggle'),
  sidebar: document.querySelector('.sidebar'),
  researchPanel: document.getElementById('researchPanel'),
  researchStatus: document.getElementById('researchStatus'),
  researchTimeline: document.getElementById('researchTimeline'),
  researchGating: document.getElementById('researchGating'),
  researchGatingBadge: document.getElementById('researchGatingBadge'),
  researchGatingMessage: document.getElementById('researchGatingMessage'),
  researchGatingList: document.getElementById('researchGatingList'),
  researchGatingFollowups: document.getElementById('researchGatingFollowups'),
  startResearch: document.getElementById('startResearch'),
  pauseResearch: document.getElementById('pauseResearch'),
  resumeResearch: document.getElementById('resumeResearch'),
  cancelResearch: document.getElementById('cancelResearch'),
};

const GRAPH_HIGHLIGHT_MS = 15000;
const DEFAULT_ITERATION_LIMIT = 8;

function createEmptyGoalLedger() {
  return {
    primaryGoal: '',
    goals: [],
    total: 0,
    active: 0,
    completed: 0,
    truncated: 0,
    lastUpdate: null,
  };
}

const state = {
  sessions: [],
  currentSession: null,
  conversations: new Map(),
  pendingStream: null,
  graphs: [],
  sessionGraphs: new Map(),
  activeGraphId: null,
  graph: {
    nodes: new Map(),
    edges: new Map(),
    counts: { total_nodes: 0, total_edges: 0, returned_nodes: 0, returned_edges: 0 },
    generatedAt: null,
    graphId: null,
  },
  graphLayout: new Map(),
  graphLayoutPhysics: new Map(),
  graphLayoutSmoothed: new Map(),
  graphLayoutPixels: new Map(),
  graphHighlights: new Map(),
  graphHighlightTimer: null,
  graphFilter: { mode: 'all', query: '' },
  metrics: {
    latest: null,
    history: [],
    detailsOpen: false,
  },
  goalLedger: createEmptyGoalLedger(),
  runStatus: { terminationReason: null, completenessScores: [] },
  iterationLimit: DEFAULT_ITERATION_LIMIT,
  sessionIterationLimits: new Map(),
  sidebarCollapsed: false,
  sessionSidebarStates: new Map(),
  layoutMode: 'balanced',
  sessionLayoutModes: new Map(),
  research: {
    jobId: null,
    status: 'idle',
    statusMessage: 'No active research run.',
    timeline: [],
    snapshot: null,
    pendingRevision: null,
    lastRevisionApplied: null,
  },
  researchEventSource: null,
};

function normalizeLayoutMode(value) {
  return value === 'graph' ? 'graph' : 'balanced';
}

function describeTerminationReason(reason, ledger) {
  if (!reason) return '';
  const active = ledger?.active ?? 0;
  const finalScore = Array.isArray(state.runStatus?.completenessScores) && state.runStatus.completenessScores.length
    ? state.runStatus.completenessScores[state.runStatus.completenessScores.length - 1]
    : null;
  const formattedScore = typeof finalScore === 'number' ? `${Math.round(finalScore * 100)}% completeness` : null;

  switch (reason) {
    case 'threshold_met':
    case 'planner_threshold_met':
      return formattedScore ? `Completed run at ${formattedScore}.` : 'Completed run and met completeness threshold.';
    case 'goals_completed':
      return 'Goals marked complete after verifying ledger updates.';
    case 'max_iterations':
    case 'max_iterations_hard':
      return active > 0
        ? `Stopped after reaching iteration limit with ${active} goal${active === 1 ? '' : 's'} still incomplete${formattedScore ? ` (${formattedScore})` : ''}.`
        : formattedScore
          ? `Stopped at iteration limit (${formattedScore}).`
          : 'Stopped at iteration limit.';
    default:
      return '';
  }
}

function hydrateRevisionState(metadata) {
  const meta = metadata && typeof metadata === 'object' ? metadata : null;
  if (!meta) {
    state.research.pendingRevision = null;
    state.research.lastRevisionApplied = null;
    return;
  }
  const revisionEvents = Array.isArray(meta.plan_revision_events) ? meta.plan_revision_events : [];
  if (meta.needs_plan_revision && revisionEvents.length) {
    const lastEvent = revisionEvents[revisionEvents.length - 1] || {};
    state.research.pendingRevision = {
      revisionId: lastEvent.revision_id || lastEvent.revisionId || `rev-${lastEvent.iteration || Date.now()}`,
      reasons: Array.isArray(lastEvent.reasons) ? lastEvent.reasons : [],
      refocus: Array.isArray(lastEvent.refocus) ? lastEvent.refocus : [],
      followUps: Array.isArray(lastEvent.follow_up_queries) ? lastEvent.follow_up_queries : [],
      alignmentScore: Number.isFinite(lastEvent.alignment_score) ? lastEvent.alignment_score : null,
      noveltyScore: Number.isFinite(lastEvent.novelty_score) ? lastEvent.novelty_score : null,
      status: 'pending',
      timestamp: new Date().toISOString(),
    };
  } else {
    state.research.pendingRevision = null;
  }

  const appliedHistory = Array.isArray(meta.plan_revision_applied) ? meta.plan_revision_applied : [];
  if (appliedHistory.length) {
    const lastApplied = appliedHistory[appliedHistory.length - 1] || {};
    state.research.lastRevisionApplied = {
      revisionId: lastApplied.revision_id || lastApplied.revisionId || null,
      appended: Array.isArray(lastApplied.appended_queries) ? lastApplied.appended_queries : [],
      reasons: Array.isArray(lastApplied.reasons) ? lastApplied.reasons : [],
      refocus: Array.isArray(lastApplied.refocus) ? lastApplied.refocus : [],
      timestamp: new Date().toISOString(),
    };
  } else if (!state.research.pendingRevision) {
    state.research.lastRevisionApplied = null;
  }
}

async function fetchJSON(path, options) {
  const res = await fetch(API(path), options);
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }
  if (res.status === 204) return null;
  return res.json();
}

async function initialize() {
  await loadSessions();
  await loadGraphs();
  state.conversations.clear();
  if (!state.sessions.length) {
    const created = await fetchJSON('/sessions', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({}),
    });
    state.sessions = [created];
    state.sessionGraphs.set(created.id, created.active_graph_id || null);
    await loadGraphs();
  }
  const firstSession = state.sessions[0];
  await selectSession(firstSession.id);
  renderConversationList();
  renderMetrics();
  renderIterationControl();
  applyLayoutClasses();
  await refreshResearchState(firstSession.id);
  renderResearchPanel();
}

elements.newChat.addEventListener('click', async () => {
  const created = await fetchJSON('/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title: 'New Conversation' }),
  });
  await loadSessions();
  state.conversations.clear();
  renderConversationList();
  await selectSession(created.id);
  await refreshGraphSnapshot();
});

elements.sessionTitle.addEventListener('change', async (e) => {
  if (!state.currentSession) return;
  const title = e.target.value.trim() || 'Untitled';
  await fetchJSON(`/sessions/${state.currentSession}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  await loadSessions();
  renderConversationList();
});

elements.fileInput.addEventListener('change', async (e) => {
  if (!state.currentSession || !e.target.files.length) return;
  for (const file of e.target.files) {
    const form = new FormData();
    form.append('file', file);
    try {
      await fetchJSON(`/sessions/${state.currentSession}/files`, {
        method: 'POST',
        body: form,
      });
    } catch (err) {
      alert(`Upload failed: ${err.message}`);
    }
  }
  e.target.value = '';
  await refreshFiles();
});

elements.composer.addEventListener('submit', async (event) => {
  event.preventDefault();
  if (!state.currentSession) return;
  const text = elements.input.value.trim();
  if (!text) return;

  const convo = state.conversations.get(state.currentSession) || [];
  convo.push({ role: 'user', content: text });
  state.conversations.set(state.currentSession, convo);
  elements.input.value = '';
  renderMessages();
  state.runStatus = { terminationReason: null, completenessScores: [] };
  renderGoalLedger();
  await runConversation();
});

if (elements.refreshGraph) {
  elements.refreshGraph.addEventListener('click', async () => {
    if (elements.refreshGraph.disabled) return;
    try {
      elements.refreshGraph.disabled = true;
      await refreshGraphSnapshot({ showSpinner: true });
    } finally {
      elements.refreshGraph.disabled = false;
    }
  });
}

if (elements.graphFilter) {
  elements.graphFilter.addEventListener('change', (event) => {
    state.graphFilter.mode = event.target.value || 'all';
    renderGraph();
  });
}

if (elements.graphSearch) {
  let graphSearchTimer = null;
  const applySearch = () => {
    state.graphFilter.query = elements.graphSearch.value || '';
    renderGraph();
  };
  elements.graphSearch.addEventListener('input', () => {
    clearTimeout(graphSearchTimer);
    graphSearchTimer = setTimeout(applySearch, 150);
  });
  elements.graphSearch.addEventListener('search', applySearch);
}

if (elements.metricsClear) {
  elements.metricsClear.addEventListener('click', () => {
    state.metrics.history = [];
    state.metrics.latest = null;
    renderMetrics();
  });
}

if (elements.metricsToggle) {
  elements.metricsToggle.addEventListener('click', () => {
    state.metrics.detailsOpen = !state.metrics.detailsOpen;
    renderMetrics();
  });
}

if (elements.graphSelect) {
  elements.graphSelect.addEventListener('change', async (event) => {
    if (!state.currentSession) {
      renderGraphSelector();
      return;
    }
    const value = event.target.value;
    if (value === '__create__') {
      const suggested = state.sessions.find((s) => s.id === state.currentSession)?.title || 'New Graph';
      const name = window.prompt('Name for the new knowledge graph?', suggested) || '';
      await createGraphForCurrentSession(name);
      return;
    }
    await attachGraphToSession(state.currentSession, value || null);
  });
}

if (elements.iterationInput) {
  elements.iterationInput.addEventListener('change', (event) => {
    if (!state.currentSession) {
      renderIterationControl();
      return;
    }
    const parsed = Number.parseInt(event.target.value, 10);
    const limit = Number.isFinite(parsed) ? Math.max(1, parsed) : state.iterationLimit || DEFAULT_ITERATION_LIMIT;
    state.iterationLimit = limit;
    state.sessionIterationLimits.set(state.currentSession, limit);
    event.target.value = limit;
  });
}

if (elements.collapseSidebar) {
  elements.collapseSidebar.addEventListener('click', () => {
    state.sidebarCollapsed = !state.sidebarCollapsed;
    if (state.currentSession) {
      state.sessionSidebarStates.set(state.currentSession, state.sidebarCollapsed);
    }
    applyLayoutClasses();
  });
}

if (elements.layoutToggle) {
  elements.layoutToggle.addEventListener('click', () => {
    const nextMode = state.layoutMode === 'graph' ? 'balanced' : 'graph';
    const normalized = normalizeLayoutMode(nextMode);
    state.layoutMode = normalized;
    if (state.currentSession) {
      state.sessionLayoutModes.set(state.currentSession, normalized);
    }
    applyLayoutClasses();
  });
}

if (elements.sidebar) {
  elements.sidebar.addEventListener('mouseenter', () => {
    if (setSidebarPeek(true)) renderGraph();
  });
  elements.sidebar.addEventListener('mouseleave', () => {
    if (setSidebarPeek(false)) renderGraph();
  });
  elements.sidebar.addEventListener('focusin', () => {
    if (setSidebarPeek(true)) renderGraph();
  });
  elements.sidebar.addEventListener('focusout', (event) => {
    const next = event.relatedTarget;
    if (!elements.sidebar.contains(next) && setSidebarPeek(false)) {
      renderGraph();
    }
  });
}

if (elements.startResearch) {
  elements.startResearch.addEventListener('click', () => startResearchRun());
}

if (elements.pauseResearch) {
  elements.pauseResearch.addEventListener('click', () => controlResearchRun('pause'));
}

if (elements.resumeResearch) {
  elements.resumeResearch.addEventListener('click', () => controlResearchRun('resume'));
}

if (elements.cancelResearch) {
  elements.cancelResearch.addEventListener('click', () => controlResearchRun('cancel'));
}

function setComposerDisabled(disabled) {
  elements.input.disabled = disabled;
  elements.sendBtn.disabled = disabled;
  if (disabled) {
    elements.composer.classList.add('loading');
  } else {
    elements.composer.classList.remove('loading');
    elements.input.focus();
  }
}

async function loadSessions() {
  const sessions = await fetchJSON('/sessions');
  state.sessions = sessions;
  state.sessionGraphs = new Map(
    sessions.map((session) => [session.id, session.active_graph_id || null])
  );
  if (!(state.sessionIterationLimits instanceof Map)) {
    state.sessionIterationLimits = new Map();
  }
  if (!(state.sessionSidebarStates instanceof Map)) {
    state.sessionSidebarStates = new Map();
  }
  if (!(state.sessionLayoutModes instanceof Map)) {
    state.sessionLayoutModes = new Map();
  }
  sessions.forEach((session) => {
    if (!state.sessionIterationLimits.has(session.id)) {
      state.sessionIterationLimits.set(session.id, DEFAULT_ITERATION_LIMIT);
    }
    if (!state.sessionSidebarStates.has(session.id)) {
      state.sessionSidebarStates.set(session.id, false);
    }
    const storedMode = state.sessionLayoutModes.get(session.id);
    state.sessionLayoutModes.set(session.id, normalizeLayoutMode(storedMode));
  });
}

async function loadGraphs() {
  state.graphs = await fetchJSON('/sessions/graphs');
}

async function loadConversation(sessionId) {
  try {
    const messages = await fetchJSON(`/sessions/${sessionId}/messages`);
    state.conversations.set(sessionId, messages);
  } catch (err) {
    console.warn('Failed to load messages', err);
    state.conversations.set(sessionId, []);
  }
}

async function saveConversation(sessionId, conversation) {
  try {
    const sanitized = (conversation || []).map((msg) => ({
      role: msg.role,
      content: msg.content,
    }));
    await fetchJSON(`/sessions/${sessionId}/messages`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(sanitized),
    });
  } catch (err) {
    console.warn('Failed to persist conversation', err);
  }
}

function renderConversationList() {
  elements.conversationList.innerHTML = '';
  state.sessions.forEach((session) => {
    const div = document.createElement('div');
    div.className = 'conversation' + (session.id === state.currentSession ? ' active' : '');
    div.setAttribute('title', session.title);
    div.setAttribute('aria-label', session.title);
    const title = document.createElement('div');
    title.className = 'title';
    title.textContent = session.title;
    title.title = session.title;
    const meta = document.createElement('div');
    meta.className = 'meta';
    const updated = new Date(session.updated_at * 1000).toLocaleString();
    meta.textContent = session.file_count ? `${session.file_count} files · ${updated}` : updated;
    div.appendChild(title);
    div.appendChild(meta);
    div.addEventListener('click', async () => {
      await selectSession(session.id);
    });
    elements.conversationList.appendChild(div);
  });
}

async function selectSession(sessionId) {
  state.currentSession = sessionId;
  state.activeGraphId = state.sessionGraphs.get(sessionId) || null;
  state.goalLedger = createEmptyGoalLedger();
  state.runStatus = { terminationReason: null, completenessScores: [] };
  state.iterationLimit = state.sessionIterationLimits.get(sessionId) || DEFAULT_ITERATION_LIMIT;
  state.sessionIterationLimits.set(sessionId, state.iterationLimit);
  state.sidebarCollapsed = state.sessionSidebarStates.get(sessionId) || false;
  state.layoutMode = normalizeLayoutMode(state.sessionLayoutModes.get(sessionId));
  state.sessionLayoutModes.set(sessionId, state.layoutMode);
  renderGoalLedger();
  renderGraphSelector();
  renderIterationControl();
  applyLayoutClasses();
  const session = state.sessions.find((s) => s.id === sessionId);
  elements.sessionTitle.value = session ? session.title : 'Conversation';
  await loadConversation(sessionId);
  renderConversationList();
  await refreshFiles();
  renderMessages();
  await refreshGraphSnapshot();
  closeResearchEventStream();
  await refreshResearchState(sessionId);
}

async function refreshFiles() {
  if (!state.currentSession) return;
  try {
    const files = await fetchJSON(`/sessions/${state.currentSession}/files`);
    elements.fileList.innerHTML = '';
    files.forEach((file) => {
      const pill = document.createElement('div');
      pill.className = 'file-pill';
      pill.textContent = file.name;
      elements.fileList.appendChild(pill);
    });
  } catch (err) {
    console.warn('Failed to fetch files', err);
  }
}

function renderMessages() {
  const convo = state.conversations.get(state.currentSession) || [];
  const isStreaming = Boolean(state.pendingStream);
  elements.messages.innerHTML = '';
  convo.forEach((msg, idx) => {
    const div = document.createElement('div');
    div.className = `msg ${msg.role}`;
    const content = document.createElement('div');
    content.className = 'msg-content';
    content.textContent = msg.content;
    div.appendChild(content);
    if (msg.role === 'assistant' && Array.isArray(msg.events) && msg.events.length) {
      const summary = document.createElement('div');
      summary.className = 'msg-meta';
      summary.textContent = summarizeTelemetry(msg.events);
      div.appendChild(summary);
      div.appendChild(renderTelemetry(msg.events));
    }
    if (msg.role === 'user') {
      const actions = document.createElement('div');
      actions.className = 'actions';
      const editBtn = document.createElement('button');
      editBtn.type = 'button';
      editBtn.textContent = 'Edit';
      editBtn.disabled = isStreaming;
      editBtn.addEventListener('click', () => editMessage(idx));
      actions.appendChild(editBtn);
      div.appendChild(actions);
    } else if (msg.role === 'assistant' && idx === convo.length - 1) {
      const actions = document.createElement('div');
      actions.className = 'actions';
      const retryBtn = document.createElement('button');
      retryBtn.type = 'button';
      retryBtn.textContent = 'Retry';
      retryBtn.disabled = isStreaming;
      retryBtn.addEventListener('click', () => retryAssistant(idx));
      actions.appendChild(retryBtn);
      div.appendChild(actions);
    }
    elements.messages.appendChild(div);
  });
  elements.messages.scrollTop = elements.messages.scrollHeight;
}

async function editMessage(index) {
  const convo = state.conversations.get(state.currentSession) || [];
  const message = convo[index];
  if (!message || message.role !== 'user') return;
  const updated = prompt('Edit your message', message.content);
  if (updated === null) return;
  const newText = updated.trim();
  if (!newText) return;
  message.content = newText;
  const trimmed = convo.slice(0, index + 1);
  state.conversations.set(state.currentSession, trimmed);
  renderMessages();
  await saveConversation(state.currentSession, trimmed);
  await runConversation();
}

async function retryAssistant(index) {
  if (!state.currentSession) return;
  if (state.pendingStream) return;
  const convo = state.conversations.get(state.currentSession) || [];
  if (!convo.length || index !== convo.length - 1) return;
  const message = convo[index];
  if (!message || message.role !== 'assistant') return;
  const trimmed = convo.slice(0, index);
  state.conversations.set(state.currentSession, trimmed);
  renderMessages();
  await saveConversation(state.currentSession, trimmed);
  await runConversation();
}

async function runConversation() {
  if (!state.currentSession) return;
  const conversation = state.conversations.get(state.currentSession) || [];
  setComposerDisabled(true);

  if (state.pendingStream) {
    state.pendingStream.abort();
    state.pendingStream = null;
  }

  const assistantPlaceholder = { role: 'assistant', content: '' };
  conversation.push(assistantPlaceholder);
  state.conversations.set(state.currentSession, conversation);
  renderMessages();
  const assistantIndex = conversation.length - 1;
  const pendingEvents = [];
  let sawGraphUpdate = false;

  const payloadMessages = conversation.slice(0, assistantIndex);

  const controller = new AbortController();
  state.pendingStream = controller;
  let aborted = false;

  // Get selected mode
  const selectedMode = elements.modeResearch.checked ? 'research' : 'discuss';

  try {
    const iterationLimit = state.iterationLimit || DEFAULT_ITERATION_LIMIT;
    const hardLimit = Math.max(iterationLimit + 2, Math.ceil(iterationLimit * 1.5));
    await streamChat({
      session_id: state.currentSession,
      messages: payloadMessages,
      tools: elements.useSearch && elements.useSearch.checked ? ['web_search'] : [],
      intent: selectedMode,
      options: {
        max_iterations: iterationLimit,
        max_iterations_hard: hardLimit,
      },
    }, {
      onDelta: (data) => {
        if (typeof data.content === 'string') {
          conversation[assistantIndex].content += data.content;
          renderMessages();
        }
      },
      onEvent: (evt) => {
        pendingEvents.push(evt);
        if (evt && (evt.stage === 'goals' || evt.goal_state)) {
          updateGoalLedgerFromEvent(evt);
        }
        if (applyGraphEvents([evt])) {
          sawGraphUpdate = true;
        }
        if (evt && evt.metrics) {
          recordMetrics(evt.stage, evt.status, evt.metrics);
        }
      },
      onComplete: (data) => {
        state.pendingStream = null;
        if (typeof data.content === 'string') {
          conversation[assistantIndex].content = data.content;
        }
        const combined = Array.isArray(data.events) && data.events.length ? data.events : pendingEvents;
        if (combined.length) {
          conversation[assistantIndex].events = combined;
          if (applyGraphEvents(combined)) {
            sawGraphUpdate = true;
          }
          combined.forEach((evt) => {
            if (evt && (evt.stage === 'goals' || evt.goal_state)) {
              updateGoalLedgerFromEvent(evt);
            }
            if (evt && evt.metrics) {
              recordMetrics(evt.stage, evt.status, evt.metrics);
            }
          });
        }
        if (data?.metadata?.metrics) {
          recordMetrics('metadata', 'complete', data.metadata.metrics);
        }
        if (Object.prototype.hasOwnProperty.call(data?.metadata || {}, 'graph_id')) {
          state.activeGraphId = data.metadata.graph_id || null;
          if (state.currentSession) {
            state.sessionGraphs.set(state.currentSession, state.activeGraphId);
            const idx = state.sessions.findIndex((s) => s.id === state.currentSession);
            if (idx >= 0) {
              state.sessions[idx].active_graph_id = state.activeGraphId;
            }
          }
          renderGraphSelector();
        }
        if (data?.metadata?.goal_state) {
          applyGoalSnapshot(data.metadata.goal_state);
        }
        state.runStatus = {
          terminationReason: data?.metadata?.termination_reason || null,
          completenessScores: Array.isArray(data?.metadata?.completeness_scores)
            ? data.metadata.completeness_scores
            : [],
        };
        renderGoalLedger();
        state.conversations.set(state.currentSession, conversation);
        renderMessages();
      },
      onError: (err) => {
        state.pendingStream = null;
        conversation[assistantIndex].content = `Error: ${err?.message || 'failed to stream'}`;
        if (!conversation[assistantIndex].events && pendingEvents.length) {
          conversation[assistantIndex].events = pendingEvents;
        }
        renderMessages();
      },
    }, controller.signal);
  } catch (err) {
    if (err.name === 'AbortError') {
      conversation.splice(assistantIndex, 1);
      aborted = true;
    } else {
      conversation[assistantIndex].content = `Error: ${err.message}`;
    }
    renderMessages();
  } finally {
    state.pendingStream = null;
    setComposerDisabled(false);
    if (!aborted) {
      await saveConversation(state.currentSession, state.conversations.get(state.currentSession) || []);
      await loadSessions();
      await loadGraphs();
      renderConversationList();
      renderGraphSelector();
      if (!sawGraphUpdate) {
        await refreshGraphSnapshot();
      }
    }
  }
}

function recordMetrics(stage, status, metrics) {
  if (!elements.metricsPanel || !metrics || typeof metrics !== 'object') return;
  const entry = {
    stage,
    status,
    metrics: { ...metrics },
    timestamp: new Date().toISOString(),
  };
  state.metrics.latest = entry;
  state.metrics.history = [entry, ...state.metrics.history].slice(0, 12);
  renderMetrics();
}

function renderMetrics() {
  if (!elements.metricsPanel) return;

  const latest = state.metrics.latest;
  const gap = latest?.metrics?.gap_followups;
  const dups = latest?.metrics?.duplicates_skipped;
  const cache = latest?.metrics?.cache_new_entries;

  if (elements.metricsGap) {
    elements.metricsGap.textContent = gap !== undefined ? gap : '–';
  }
  if (elements.metricsDuplicates) {
    elements.metricsDuplicates.textContent = dups !== undefined ? dups : '–';
  }
  if (elements.metricsCache) {
    elements.metricsCache.textContent = cache !== undefined ? cache : '–';
  }

  if (elements.metricsHistory) {
    elements.metricsHistory.innerHTML = '';
    if (!state.metrics.history.length) {
      const empty = document.createElement('li');
      empty.className = 'metrics-history-empty';
      empty.textContent = 'No runs yet.';
      elements.metricsHistory.appendChild(empty);
    } else {
      state.metrics.history.forEach((entry) => {
        const li = document.createElement('li');
        li.className = 'metrics-history-item';
        const time = formatTimestamp(entry.timestamp);
        const summary = formatMetrics(entry.metrics);
        li.textContent = `${time} · ${entry.stage || 'stage'} ${entry.status || ''}${summary ? ` · ${summary}` : ''}`;
        elements.metricsHistory.appendChild(li);
      });
    }
  }

  renderMetricsChart();

  if (elements.metricsDetails) {
    elements.metricsDetails.classList.toggle('hidden', !state.metrics.detailsOpen);
  }
  if (elements.metricsToggle) {
    elements.metricsToggle.textContent = state.metrics.detailsOpen ? 'Hide details' : 'Show details';
  }

  renderResearchPanel();
  renderGoalLedger();
}

function describeResearchStatus(status) {
  switch (status) {
    case 'starting':
      return 'Starting research run…';
    case 'created':
      return 'Research job created.';
    case 'running':
      return 'Research run in progress.';
    case 'paused':
      return 'Research run paused.';
    case 'pause_requested':
      return 'Pause requested…';
    case 'plan_revision_required':
    case 'needs_plan_revision':
      return 'Plan revision needed. Review gating guidance and press Resume when ready.';
    case 'plan_revision_resumed':
      return 'Resuming after plan revision…';
    case 'completed':
      return 'Research run completed.';
    case 'cancelled':
      return 'Research run cancelled.';
    case 'error':
      return 'Research run encountered an error.';
    default:
      return 'No active research run.';
  }
}

function pushResearchTimelineEntry(entry) {
  const timestamp = entry.timestamp || new Date().toISOString();
  const id = entry.id || `${timestamp}-${Math.random().toString(36).slice(2, 8)}`;
  const normalized = {
    id,
    title: entry.title || 'Update',
    message: entry.message || '',
    meta: entry.meta || '',
    status: entry.status || '',
    stage: entry.stage || '',
    timestamp,
  };
  state.research.timeline = [normalized, ...state.research.timeline].slice(0, 60);
  renderResearchPanel();
}

function setResearchStatus(status, message) {
  state.research.status = status;
  state.research.statusMessage = message || describeResearchStatus(status);
  renderResearchPanel();
}

function renderResearchPanel() {
  if (!elements.researchPanel) return;
  const research = state.research || {};
  const status = research.status || 'idle';
  const statusText = research.statusMessage || describeResearchStatus(status);
  if (elements.researchStatus) {
    elements.researchStatus.textContent = statusText;
  }

  const activeStatuses = new Set([
    'running',
    'paused',
    'starting',
    'pause_requested',
    'plan_revision_required',
    'needs_plan_revision',
    'plan_revision_resumed',
  ]);
  const isActive = activeStatuses.has(status);
  const canPause = status === 'running';
  const canResume = ['paused', 'plan_revision_required', 'needs_plan_revision', 'pause_requested'].includes(status);
  const canCancel = ['running', 'paused', 'needs_plan_revision', 'pause_requested', 'plan_revision_required', 'starting', 'plan_revision_resumed'].includes(status);

  if (elements.startResearch) elements.startResearch.disabled = isActive;
  if (elements.pauseResearch) elements.pauseResearch.disabled = !canPause;
  if (elements.resumeResearch) elements.resumeResearch.disabled = !canResume;
  if (elements.cancelResearch) elements.cancelResearch.disabled = !canCancel;

  renderResearchGating();

  if (!elements.researchTimeline) return;
  elements.researchTimeline.innerHTML = '';
  if (!Array.isArray(research.timeline) || !research.timeline.length) {
    const empty = document.createElement('li');
    empty.className = 'research-empty';
    empty.textContent = 'Timeline will appear once a run starts.';
    elements.researchTimeline.appendChild(empty);
    return;
  }

  research.timeline.forEach((entry) => {
    const item = document.createElement('li');
    item.className = 'research-event';
    const heading = document.createElement('div');
    heading.className = 'event-heading';
    const title = document.createElement('span');
    title.textContent = entry.title || 'Update';
    heading.appendChild(title);
    const time = document.createElement('span');
    time.textContent = formatTimestamp(entry.timestamp);
    heading.appendChild(time);
    item.appendChild(heading);

    if (entry.message) {
      const message = document.createElement('div');
      message.className = 'event-message';
      message.textContent = entry.message;
      item.appendChild(message);
    }
    if (entry.meta) {
      const meta = document.createElement('div');
      meta.className = 'event-meta';
      meta.textContent = entry.meta;
      item.appendChild(meta);
    }
    elements.researchTimeline.appendChild(item);
  });
}

function appendGatingSection(listEl, label, values) {
  if (!listEl || !Array.isArray(values) || !values.length) return;
  const li = document.createElement('li');
  const heading = document.createElement('span');
  heading.className = 'gating-label';
  heading.textContent = label;
  const body = document.createElement('div');
  body.textContent = values.join(' · ');
  li.appendChild(heading);
  li.appendChild(body);
  listEl.appendChild(li);
}

function renderResearchGating() {
  const container = elements.researchGating;
  if (!container) return;
  const badge = elements.researchGatingBadge;
  const messageEl = elements.researchGatingMessage;
  const listEl = elements.researchGatingList;
  const followupsEl = elements.researchGatingFollowups;

  container.classList.add('hidden');
  container.classList.remove('is-success', 'is-acknowledged');
  if (listEl) listEl.innerHTML = '';
  if (followupsEl) {
    followupsEl.textContent = '';
    followupsEl.classList.add('hidden');
  }

  const research = state.research || {};
  const pending = research.pendingRevision;
  const applied = !pending ? research.lastRevisionApplied : null;

  if (pending) {
    container.classList.remove('hidden');
    if (pending.status === 'acknowledged') {
      container.classList.add('is-acknowledged');
    }
    if (badge) {
      badge.textContent = pending.status === 'acknowledged' ? 'Resuming' : 'Revision required';
    }
    const scores = [];
    if (Number.isFinite(pending.alignmentScore)) {
      scores.push(`alignment ${Math.round(pending.alignmentScore * 100)}%`);
    }
    if (Number.isFinite(pending.noveltyScore)) {
      scores.push(`novelty ${Math.round(pending.noveltyScore * 100)}%`);
    }
    const summarySuffix = scores.length ? ` (${scores.join(', ')})` : '';
    if (messageEl) {
      messageEl.textContent =
        pending.status === 'acknowledged'
          ? `Resume requested. Planner will re-run with critic guidance${summarySuffix}.`
          : `Critic gating requested a plan revision. Review guidance then press Resume${summarySuffix}.`;
    }
    if (listEl) {
      const reasons = Array.isArray(pending.reasons) ? pending.reasons : [];
      const refocus = Array.isArray(pending.refocus) ? pending.refocus : [];
      appendGatingSection(listEl, 'Reasons', reasons);
      appendGatingSection(listEl, 'Refocus', refocus);
      listEl.classList.toggle('hidden', !reasons.length && !refocus.length);
    }
    const followUps = Array.isArray(pending.followUps) ? pending.followUps : [];
    if (followupsEl) {
      if (followUps.length) {
        followupsEl.textContent = `Follow-up ideas: ${followUps.join(' · ')}`;
        followupsEl.classList.remove('hidden');
      } else {
        followupsEl.classList.add('hidden');
      }
    }
    return;
  }

  if (applied) {
    container.classList.remove('hidden');
    container.classList.add('is-success');
    if (badge) {
      badge.textContent = 'Revision applied';
    }
    const appended = Array.isArray(applied.appended) ? applied.appended : [];
    if (messageEl) {
      const appendedText = appended.length
        ? `Planner added ${appended.length} follow-up ${appended.length === 1 ? 'query' : 'queries'}.`
        : 'Planner resumed with revised plan.';
      messageEl.textContent = `Plan revision applied successfully. ${appendedText}`;
    }
    if (listEl) {
      const reasons = Array.isArray(applied.reasons) ? applied.reasons : [];
      const refocus = Array.isArray(applied.refocus) ? applied.refocus : [];
      appendGatingSection(listEl, 'Reasons', reasons);
      appendGatingSection(listEl, 'Refocus', refocus);
      listEl.classList.toggle('hidden', !reasons.length && !refocus.length);
    }
    if (followupsEl) {
      if (Array.isArray(applied.appended) && applied.appended.length) {
        followupsEl.textContent = `Appended queries: ${applied.appended.join(' · ')}`;
        followupsEl.classList.remove('hidden');
      } else {
        followupsEl.textContent = '';
        followupsEl.classList.add('hidden');
      }
    }
  }
}

function closeResearchEventStream() {
  if (state.researchEventSource) {
    state.researchEventSource.close();
    state.researchEventSource = null;
  }
}

function handleResearchEvent(event) {
  if (!event || typeof event !== 'object') return;
  const { type, job_id: jobId, payload } = event;
  if (jobId && !state.research.jobId) {
    state.research.jobId = jobId;
  }

  if (type === 'job.snapshot') {
    if (payload && typeof payload.state === 'object') {
      state.research.snapshot = payload.state;
      hydrateRevisionState(payload.state.metadata || {});
      let status = payload.state.status || state.research.status || 'running';
      if (
        status === 'running'
        && payload.state.metadata
        && typeof payload.state.metadata === 'object'
        && payload.state.metadata.needs_plan_revision
      ) {
        status = 'plan_revision_required';
      }
      state.research.jobId = payload.state.job_id || state.research.jobId || jobId || null;
      pushResearchTimelineEntry({
        title: 'Snapshot',
        message: `Loaded snapshot with status ${status}`,
        timestamp: new Date().toISOString(),
      });
      setResearchStatus(status, describeResearchStatus(status));
    }
    return;
  }

  if (type === 'job.status') {
    const status = (payload && payload.status) || 'unknown';
    const reason = payload && payload.error ? ` (${payload.error})` : '';
    pushResearchTimelineEntry({
      title: 'Job status',
      message: `Status → ${status.toUpperCase()}${reason}`,
      status,
      timestamp: new Date().toISOString(),
    });
    setResearchStatus(status, describeResearchStatus(status));
    if (status === 'completed' || status === 'cancelled' || status === 'error') {
      state.research.pendingRevision = null;
      state.research.lastRevisionApplied = null;
      closeResearchEventStream();
    }
    return;
  }

  if (type === 'orchestrator.event') {
    const payloadEvent = payload?.event || payload?.type;
    if (payloadEvent !== 'orchestrator.event') return;
    const data = payload.data || {};
    const stage = data.stage || data.type || 'orchestrator';
    const status = data.status || '';
    const metricsInfo = data.metrics ? formatMetrics(data.metrics) : '';
    if (stage === 'gating') {
      if (status === 'plan_revision') {
        state.research.lastRevisionApplied = null;
        state.research.pendingRevision = {
          revisionId: data.revision_id || data.revisionId || `rev-${Date.now()}`,
          reasons: Array.isArray(data.reasons) ? data.reasons : [],
          refocus: Array.isArray(data.refocus) ? data.refocus : [],
          followUps: Array.isArray(data.follow_up_queries) ? data.follow_up_queries : [],
          alignmentScore: Number.isFinite(data.alignment_score) ? data.alignment_score : null,
          noveltyScore: Number.isFinite(data.novelty_score) ? data.novelty_score : null,
          status: 'pending',
          timestamp: new Date().toISOString(),
        };
      } else if (status === 'awaiting_resume') {
        if (state.research.pendingRevision) {
          state.research.pendingRevision.status = 'pending';
        } else {
          state.research.pendingRevision = {
            revisionId: data.revision_id || data.revisionId || `rev-${Date.now()}`,
            reasons: Array.isArray(data.reasons) ? data.reasons : [],
            refocus: Array.isArray(data.refocus) ? data.refocus : [],
            followUps: Array.isArray(data.follow_up_queries) ? data.follow_up_queries : [],
            alignmentScore: Number.isFinite(data.alignment_score) ? data.alignment_score : null,
            noveltyScore: Number.isFinite(data.novelty_score) ? data.novelty_score : null,
            status: 'pending',
            timestamp: new Date().toISOString(),
          };
        }
      } else if (status === 'plan_revision_applied') {
        state.research.lastRevisionApplied = {
          revisionId: data.revision_id || data.revisionId || null,
          appended: Array.isArray(data.appended_queries) ? data.appended_queries : [],
          reasons: Array.isArray(data.reasons) ? data.reasons : [],
          refocus: Array.isArray(data.refocus) ? data.refocus : [],
          timestamp: new Date().toISOString(),
        };
        state.research.pendingRevision = null;
      }
    }
    const messageParts = [];
    if (status) messageParts.push(`Status: ${status}`);
    if (data.reasoning) messageParts.push(data.reasoning);
    if (data.recommendation) messageParts.push(`Recommendation: ${data.recommendation}`);
    if (stage === 'gating' && Array.isArray(data.reasons) && data.reasons.length) {
      messageParts.push(`Reasons: ${data.reasons.join(' · ')}`);
    }
    if (stage === 'gating') {
      if (Number.isFinite(data.alignment_score)) {
        messageParts.push(`Alignment ${Math.round(data.alignment_score * 100)}%`);
      }
      if (Number.isFinite(data.novelty_score)) {
        messageParts.push(`Novelty ${Math.round(data.novelty_score * 100)}%`);
      }
      if (Array.isArray(data.refocus) && data.refocus.length) {
        messageParts.push(`Refocus: ${data.refocus.slice(0, 2).join(' | ')}${data.refocus.length > 2 ? ' …' : ''}`);
      }
      if (Array.isArray(data.follow_up_queries) && data.follow_up_queries.length) {
        messageParts.push(`Follow-ups: ${data.follow_up_queries.slice(0, 2).join(' | ')}${data.follow_up_queries.length > 2 ? ' …' : ''}`);
      }
      if (Array.isArray(data.appended_queries) && data.appended_queries.length) {
        messageParts.push(`Appended: ${data.appended_queries.slice(0, 2).join(' | ')}${data.appended_queries.length > 2 ? ' …' : ''}`);
      }
    }
    if (Array.isArray(data.plan_tasks) && data.plan_tasks.length) {
      const taskSummary = data.plan_tasks
        .map((task) => task.description || task.id)
        .filter(Boolean)
        .slice(0, 4)
        .join(' · ');
      if (taskSummary) {
        messageParts.push(`Plan tasks: ${taskSummary}${data.plan_tasks.length > 4 ? ' …' : ''}`);
      }
      const criteriaSummary = data.plan_tasks
        .map((task) => Array.isArray(task.acceptance_criteria) ? task.acceptance_criteria.slice(0, 2).join('; ') : '')
        .filter(Boolean)
        .slice(0, 3)
        .join(' | ');
      if (criteriaSummary) {
        messageParts.push(`Criteria: ${criteriaSummary}${data.plan_tasks.length > 3 ? ' …' : ''}`);
      }
      const coverageSummary = data.plan_tasks
        .map((task) => (Number.isFinite(task.coverage_target) ? `${Math.round(task.coverage_target * 100)}%` : null))
        .filter(Boolean)
        .join(', ');
      if (coverageSummary) {
        messageParts.push(`Coverage targets: ${coverageSummary}`);
      }
      const riskSummary = data.plan_tasks
        .map((task) => task.risk)
        .filter(Boolean)
        .slice(0, 2)
        .join(' | ');
      if (riskSummary) {
        messageParts.push(`Risks: ${riskSummary}${data.plan_tasks.length > 2 ? ' …' : ''}`);
      }
    }
    if (Array.isArray(data.gap_suggestions) && data.gap_suggestions.length) {
      const gapPreview = data.gap_suggestions.slice(0, 3).join(' · ');
      messageParts.push(`Gap follow-ups: ${gapPreview}${data.gap_suggestions.length > 3 ? ' …' : ''}`);
    }
    if (data.graph_summary && typeof data.graph_summary === 'object') {
      const totalNodes = data.graph_summary.total_nodes ?? data.graph_summary.nodes_total;
      const totalEdges = data.graph_summary.total_edges ?? data.graph_summary.edges_total;
      const summaryPieces = [];
      if (Number.isFinite(totalNodes)) summaryPieces.push(`nodes=${totalNodes}`);
      if (Number.isFinite(totalEdges)) summaryPieces.push(`edges=${totalEdges}`);
      if (summaryPieces.length) {
        messageParts.push(`Graph: ${summaryPieces.join(', ')}`);
      }
    }
    const message = messageParts.join(' · ');
    pushResearchTimelineEntry({
      title: stage,
      message: message || `Event received from ${stage}`,
      meta: metricsInfo,
      status,
      stage,
      timestamp: new Date().toISOString(),
    });
    if (data.goal_state) {
      applyGoalSnapshot(data.goal_state);
    }
    if (data.metrics) {
      recordMetrics(stage, status || 'update', data.metrics);
    }
    if (data.assessment && typeof data.assessment === 'object') {
      const assessment = data.assessment;
      const pieces = [];
      if (Number.isFinite(assessment.completeness_score)) {
        pieces.push(`completeness ${Math.round(assessment.completeness_score * 100)}%`);
      }
      if (Number.isFinite(assessment.alignment_score)) {
        pieces.push(`alignment ${Math.round(assessment.alignment_score * 100)}%`);
      }
      if (Number.isFinite(assessment.novelty_score)) {
        pieces.push(`novelty ${Math.round(assessment.novelty_score * 100)}%`);
      }
      if (assessment.recommendation) {
        pieces.push(`recommendation: ${assessment.recommendation}`);
      }
      if (pieces.length) {
        messageParts.push(`Assessment → ${pieces.join(', ')}`);
      }
      if (Array.isArray(assessment.refocus_recommendations) && assessment.refocus_recommendations.length) {
        const refocus = assessment.refocus_recommendations.slice(0, 3).join(' · ');
        messageParts.push(`Refocus: ${refocus}${assessment.refocus_recommendations.length > 3 ? ' …' : ''}`);
      }
      if (Array.isArray(assessment.follow_up_queries) && assessment.follow_up_queries.length) {
        messageParts.push(`Follow-ups: ${assessment.follow_up_queries.slice(0, 2).join(' | ')}`);
      }
    }
  }
}

function openResearchEventStream(jobId) {
  if (!jobId || typeof EventSource === 'undefined') return;
  if (state.researchEventSource) {
    state.researchEventSource.close();
  }
  const url = API(`/research/${jobId}/events`);
  const source = new EventSource(url);
  state.researchEventSource = source;
  source.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      handleResearchEvent(data);
    } catch (err) {
      console.warn('Failed to parse research event', err);
    }
  };
  source.onerror = (err) => {
    console.warn('Research SSE error', err);
    if (state.research.status === 'running') {
      setResearchStatus('running', 'Connection hiccup…waiting to reconnect.');
    }
  };
}

async function refreshResearchState(sessionId) {
  if (!sessionId) return;
  try {
    const jobs = await fetchJSON(`/research?session_id=${encodeURIComponent(sessionId)}`);
    if (!Array.isArray(jobs) || !jobs.length) {
      closeResearchEventStream();
      state.research = {
        jobId: null,
        status: 'idle',
        statusMessage: 'No active research run.',
        timeline: [],
        snapshot: null,
        pendingRevision: null,
        lastRevisionApplied: null,
      };
      renderResearchPanel();
      return;
    }
    const latest = jobs[0];
    state.research.jobId = latest.job_id;
    state.research.snapshot = latest.state || null;
    hydrateRevisionState((latest.state && latest.state.metadata) || {});
    let status = latest.status || 'idle';
    if (
      status === 'running'
      && latest.state
      && latest.state.metadata
      && latest.state.metadata.needs_plan_revision
    ) {
      status = 'plan_revision_required';
    }
    state.research.status = status;
    state.research.statusMessage = describeResearchStatus(status);
    state.research.timeline = [];
    renderResearchPanel();
    const streamableStatuses = new Set(['running', 'paused', 'plan_revision_required', 'pause_requested', 'needs_plan_revision']);
    if (streamableStatuses.has(state.research.status)) {
      openResearchEventStream(latest.job_id);
    } else {
      closeResearchEventStream();
    }
  } catch (err) {
    console.warn('Failed to refresh research state', err);
  }
}

async function startResearchRun() {
  if (!state.currentSession) {
    alert('Select a session before starting a research run.');
    return;
  }
  const conversation = state.conversations.get(state.currentSession) || [];
  if (!conversation.length) {
    alert('Add at least one message before starting a research run.');
    return;
  }
  const messages = conversation.map((msg) => ({ role: msg.role, content: msg.content }));
  const payload = {
    session_id: state.currentSession,
    messages,
    graph_id: state.sessionGraphs.get(state.currentSession) || null,
    options: {
      max_steps: state.iterationLimit || DEFAULT_ITERATION_LIMIT,
    },
  };
  try {
    state.research.pendingRevision = null;
    state.research.lastRevisionApplied = null;
    setResearchStatus('starting', 'Starting research run…');
    state.research.timeline = [];
    renderResearchPanel();
    const response = await fetchJSON('/research', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.research.jobId = response.job_id;
    state.research.status = response.status || 'running';
    state.research.snapshot = response.state || null;
    pushResearchTimelineEntry({
      title: 'Job created',
      message: `Created job ${response.job_id}`,
      timestamp: new Date().toISOString(),
    });
    renderResearchPanel();
    openResearchEventStream(response.job_id);
  } catch (err) {
    console.error('Failed to start research run', err);
    setResearchStatus('error', `Failed to start run: ${err.message || err}`);
  }
}

async function controlResearchRun(action) {
  if (!state.research?.jobId) return;
  const previousRevision = state.research.pendingRevision
    ? { ...state.research.pendingRevision }
    : null;
  if (action === 'resume' && state.research.pendingRevision) {
    state.research.pendingRevision = {
      ...state.research.pendingRevision,
      status: 'acknowledged',
    };
    renderResearchPanel();
  }
  try {
    const response = await fetchJSON(`/research/${state.research.jobId}/control`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    pushResearchTimelineEntry({
      title: 'Control',
      message: `${action.charAt(0).toUpperCase()}${action.slice(1)} requested.`,
      timestamp: new Date().toISOString(),
    });
    state.research.status = response.status || state.research.status;
    state.research.snapshot = response.state || state.research.snapshot;
    state.research.statusMessage = describeResearchStatus(state.research.status);
    renderResearchPanel();
    if (state.research.status === 'completed' || state.research.status === 'cancelled' || state.research.status === 'error') {
      closeResearchEventStream();
    } else if (!state.researchEventSource || state.researchEventSource.readyState === EventSource.CLOSED) {
      openResearchEventStream(state.research.jobId);
    }
  } catch (err) {
    if (action === 'resume' && previousRevision) {
      state.research.pendingRevision = previousRevision;
      renderResearchPanel();
    }
    console.error(`Failed to ${action} run`, err);
    pushResearchTimelineEntry({
      title: 'Control error',
      message: `Failed to ${action} run: ${err.message || err}`,
      timestamp: new Date().toISOString(),
    });
    setResearchStatus('error', `Failed to ${action} run.`);
  }
}

function updateGoalLedgerFromEvent(evt) {
  if (!evt || typeof evt !== 'object') return;
  const snapshot = evt.goal_state;
  if (snapshot && typeof snapshot === 'object') {
    applyGoalSnapshot(snapshot);
    return;
  }
  const partial = {
    primary_goal: state.goalLedger.primaryGoal,
    goals: state.goalLedger.goals,
  };
  if (typeof evt.active_goals === 'number' || typeof evt.total_goals === 'number') {
    partial.total = typeof evt.total_goals === 'number' ? evt.total_goals : state.goalLedger.total;
    const active = typeof evt.active_goals === 'number' ? evt.active_goals : state.goalLedger.active;
    partial.active = active;
    partial.completed = Math.max(0, (partial.total || 0) - active);
  }
  applyGoalSnapshot(partial);
}

function applyGoalSnapshot(snapshot) {
  if (!elements.goalPanel || !snapshot || typeof snapshot !== 'object') return;
  const goals = Array.isArray(snapshot.goals) ? snapshot.goals.map((goal) => ({
    id: goal.id ?? goal.goal_id ?? '',
    description: goal.description ?? goal.name ?? '',
    status: goal.status ?? 'pending',
    priority: typeof goal.priority === 'number' ? goal.priority : undefined,
    parent_goal_id: goal.parent_goal_id,
  })) : [];
  const total = typeof snapshot.total === 'number' ? snapshot.total : goals.length;
  const active = typeof snapshot.active === 'number'
    ? snapshot.active
    : goals.filter((goal) => goal.status !== 'complete').length;
  const completed = typeof snapshot.completed === 'number'
    ? snapshot.completed
    : goals.filter((goal) => goal.status === 'complete').length;
  state.goalLedger = {
    primaryGoal: snapshot.primary_goal || state.goalLedger.primaryGoal || '',
    goals,
    total,
    active,
    completed,
    truncated: snapshot.truncated || 0,
    lastUpdate: new Date().toISOString(),
  };
  renderGoalLedger();
}

function renderGoalLedger() {
  if (!elements.goalPanel) return;
  const ledger = state.goalLedger;
  if (elements.goalSummary) {
    if (!ledger || (!ledger.primaryGoal && !ledger.total)) {
      elements.goalSummary.textContent = 'No goals yet.';
    } else {
      const activeText = `${ledger.active ?? 0} active`;
      const completedText = `${ledger.completed ?? 0} complete`;
      const totalText = `${ledger.total ?? 0} total`;
      elements.goalSummary.textContent = `${ledger.primaryGoal || 'Goals'} · ${activeText} · ${completedText} · ${totalText}`;
    }
  }

  if (elements.goalStatus) {
    const message = describeTerminationReason(state.runStatus?.terminationReason, ledger);
    elements.goalStatus.textContent = message || '';
  }

  if (!elements.goalList) return;
  elements.goalList.innerHTML = '';
  if (!ledger || !Array.isArray(ledger.goals) || !ledger.goals.length) {
    const empty = document.createElement('li');
    empty.className = 'goals-empty';
    empty.textContent = 'No active goals yet.';
    elements.goalList.appendChild(empty);
    return;
  }

  ledger.goals.forEach((goal) => {
    const item = document.createElement('li');
    const status = (goal.status || 'pending').toLowerCase();
    item.className = `goal-item ${status}`;

    const title = document.createElement('div');
    title.className = 'goal-title';
    const text = document.createElement('span');
    text.textContent = goal.description || goal.id || 'Goal';
    const statusTag = document.createElement('span');
    statusTag.className = 'goal-status';
    statusTag.textContent = statusToLabel(status);
    title.appendChild(text);
    title.appendChild(statusTag);
    item.appendChild(title);

    const metaItems = [];
    if (goal.id) metaItems.push(`ID ${goal.id}`);
    if (typeof goal.priority === 'number') metaItems.push(`Priority ${goal.priority.toFixed(2)}`);
    if (goal.parent_goal_id) metaItems.push(`Parent ${goal.parent_goal_id}`);

    if (metaItems.length) {
      const meta = document.createElement('div');
      meta.className = 'goal-meta';
      meta.textContent = metaItems.join(' · ');
      item.appendChild(meta);
    }

    elements.goalList.appendChild(item);
  });

  if (ledger.truncated) {
    const more = document.createElement('li');
    more.className = 'goals-empty';
    more.textContent = `+${ledger.truncated} more goals (view in API logs)`;
    elements.goalList.appendChild(more);
  }
}

function renderGraphSelector() {
  if (!elements.graphSelect) return;
  const select = elements.graphSelect;
  select.innerHTML = '';

  const noGraphOption = document.createElement('option');
  noGraphOption.value = '';
  noGraphOption.textContent = 'No graph connected';
  select.appendChild(noGraphOption);

  state.graphs.forEach((graph) => {
    const option = document.createElement('option');
    option.value = graph.id;
    option.textContent = graph.name;
    select.appendChild(option);
  });

  const createOption = document.createElement('option');
  createOption.value = '__create__';
  createOption.textContent = '+ Create new graph';
  select.appendChild(createOption);

  if (!state.currentSession) {
    select.value = '';
    select.disabled = true;
    return;
  }

  select.disabled = false;
  const active = state.activeGraphId || '';
  select.value = active || '';
}

async function attachGraphToSession(sessionId, graphId) {
  if (!sessionId) return;
  const payload = { graph_id: graphId };
  const response = await fetchJSON(`/sessions/${sessionId}/graph`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  state.activeGraphId = response.active_graph_id || null;
  state.sessionGraphs.set(sessionId, state.activeGraphId);
  const idx = state.sessions.findIndex((s) => s.id === sessionId);
  if (idx >= 0) {
    state.sessions[idx].active_graph_id = state.activeGraphId;
  }
  renderGraphSelector();
  await refreshGraphSnapshot();
}

async function createGraphForCurrentSession(name) {
  if (!state.currentSession) return;
  const payload = {};
  if (name && name.trim()) {
    payload.name = name.trim();
  }
  const response = await fetchJSON(`/sessions/${state.currentSession}/graph`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  state.activeGraphId = response.active_graph_id || null;
  state.sessionGraphs.set(state.currentSession, state.activeGraphId);
  await loadGraphs();
  const idx = state.sessions.findIndex((s) => s.id === state.currentSession);
  if (idx >= 0) {
    state.sessions[idx].active_graph_id = state.activeGraphId;
  }
  renderGraphSelector();
  await refreshGraphSnapshot();
}

function statusToLabel(status) {
  switch ((status || '').toLowerCase()) {
    case 'complete':
      return 'Complete';
    case 'in_progress':
    case 'in-progress':
      return 'In progress';
    default:
      return 'Pending';
  }
}

function parseSSEChunk(raw) {
  const lines = raw.split(/\r?\n/);
  let event = 'message';
  const dataLines = [];
  for (const line of lines) {
    if (!line) continue;
    if (line.startsWith(':')) continue;
    if (line.startsWith('event:')) {
      event = line.slice(6).trim();
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice(5).trim());
    }
  }
  return { event, data: dataLines.join('\n') };
}

async function streamChat(payload, handlers, signal) {
  const safeHandlers = {
    onDelta: handlers.onDelta || (() => {}),
    onEvent: handlers.onEvent || (() => {}),
    onComplete: handlers.onComplete || (() => {}),
    onError: handlers.onError || (() => {}),
    onOther: handlers.onOther || (() => {}),
  };
  const res = await fetch(API('/chat'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
    cache: 'no-store',
  });

  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `HTTP ${res.status}`);
  }

  if (!res.body) {
    const data = await res.json().catch(() => ({}));
    safeHandlers.onComplete(data);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  const flushBuffer = () => {
    const events = [];
    while (true) {
      const idxCRLF = buffer.indexOf('\r\n\r\n');
      const idxLF = buffer.indexOf('\n\n');
      let idx = -1;
      let delimiterLength = 0;
      if (idxCRLF !== -1 && (idxLF === -1 || idxCRLF <= idxLF)) {
        idx = idxCRLF;
        delimiterLength = 4;
      } else if (idxLF !== -1) {
        idx = idxLF;
        delimiterLength = 2;
      }
      if (idx === -1) break;
      const chunk = buffer.slice(0, idx);
      buffer = buffer.slice(idx + delimiterLength);
      if (!chunk.trim()) continue;
      events.push(parseSSEChunk(chunk));
    }
    return events;
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    for (const evt of flushBuffer()) {
      let payloadData = evt.data;
      try {
        payloadData = payloadData ? JSON.parse(payloadData) : {};
      } catch (err) {
        payloadData = { message: payloadData };
      }

      dispatchEvent(evt.event, payloadData, safeHandlers);
    }
  }

  buffer += decoder.decode();
  for (const evt of flushBuffer()) {
    let payloadData = evt.data;
    try {
      payloadData = payloadData ? JSON.parse(payloadData) : {};
    } catch (err) {
      payloadData = { message: payloadData };
    }
    dispatchEvent(evt.event, payloadData, safeHandlers);
  }
}

function dispatchEvent(eventName, payloadData, handlers) {
  switch (eventName) {
    case 'message.delta':
      handlers.onDelta(payloadData);
      break;
    case 'orchestrator.event':
      handlers.onEvent(payloadData);
      break;
    case 'message.complete':
      handlers.onComplete(payloadData);
      break;
    case 'error':
      handlers.onError(payloadData);
      break;
    default:
      handlers.onOther(eventName, payloadData);
  }
}

function renderTelemetry(events) {
  const details = document.createElement('details');
  details.className = 'telemetry';
  const summary = document.createElement('summary');
  summary.textContent = `Trace (${events.length})`;
  details.appendChild(summary);
  const list = document.createElement('ul');
  list.className = 'telemetry-list';
  events.forEach((evt) => {
    const item = document.createElement('li');
    item.className = 'telemetry-event';
    const time = document.createElement('span');
    time.className = 'telemetry-time';
    if (typeof evt.elapsed_ms === 'number') {
      time.textContent = `[${formatMs(evt.elapsed_ms)}]`;
    } else {
      time.textContent = '';
    }
    const desc = document.createElement('span');
    desc.className = 'telemetry-desc';
    desc.textContent = describeTelemetry(evt);
    item.appendChild(time);
    item.appendChild(desc);
    list.appendChild(item);
  });
  details.appendChild(list);
  return details;
}

function summarizeTelemetry(events) {
  const telemetryEvents = events.filter((evt) => evt && evt.type === 'telemetry');
  if (!telemetryEvents.length) return 'Trace available';
  const llmComplete = telemetryEvents.find((evt) => evt.stage === 'llm' && evt.status === 'complete');
  const streamComplete = telemetryEvents.find((evt) => evt.stage === 'stream' && evt.status === 'complete');
  const parts = [];
  if (llmComplete) {
    const tokens = typeof llmComplete.token_count === 'number' ? `${llmComplete.token_count} tokens` : null;
    const duration = typeof llmComplete.duration_ms === 'number' ? formatMs(llmComplete.duration_ms) : null;
    const segment = [tokens, duration].filter(Boolean).join(' · ');
    if (segment) {
      parts.push(`LLM ${segment}`);
    }
  }
  if (streamComplete && typeof streamComplete.elapsed_ms === 'number') {
    parts.push(`Total ${formatMs(streamComplete.elapsed_ms)}`);
  }
  const responseMetrics = telemetryEvents.find(
    (evt) => evt.stage === 'response_generation' && evt.status === 'complete'
  );
  if (responseMetrics && responseMetrics.metrics) {
    const metricsSummary = formatMetrics(responseMetrics.metrics);
    if (metricsSummary) {
      parts.push(metricsSummary);
    }
  }
  return parts.length ? parts.join(' · ') : 'Trace available';
}

function describeTelemetry(evt) {
  if (!evt || typeof evt !== 'object') return 'event';
  if (evt.type === 'telemetry') {
    const stage = evt.stage || 'stage';
    const status = evt.status || 'status';
    const details = [];
    if (typeof evt.duration_ms === 'number') {
      details.push(`duration ${formatMs(evt.duration_ms)}`);
    }
    if (typeof evt.token_count === 'number') {
      details.push(`${evt.token_count} tokens`);
    }
    const metricsSummary = formatMetrics(evt.metrics);
    if (metricsSummary) {
      details.push(metricsSummary);
    }
    return `${stage} ${status}${details.length ? ` · ${details.join(' · ')}` : ''}`;
  }
  if (evt.type === 'tool') {
    const duration = typeof evt.elapsed_ms === 'number' ? ` · ${formatMs(evt.elapsed_ms)}` : '';
    const chunkInfo = Array.isArray(evt.chunks) ? ` · ${evt.chunks.length} chunks` : '';
    return `tool ${evt.name || ''}${duration}${chunkInfo}`.trim();
  }
  if (evt.type === 'tool_blocked') {
    return `tool ${evt.name || ''} blocked: ${evt.reason || 'blocked'}`;
  }
  if (evt.type === 'tool_quota') {
    const duration = typeof evt.elapsed_ms === 'number' ? ` after ${formatMs(evt.elapsed_ms)}` : '';
    return `tool ${evt.name || ''} quota exceeded${duration}`.trim();
  }
  if (evt.type === 'graph_upsert') {
    const nodes = Array.isArray(evt.nodes) ? evt.nodes.length : 0;
    const edges = Array.isArray(evt.edges) ? evt.edges.length : 0;
    return `graph upsert · ${nodes} nodes${edges ? ` · ${edges} edges` : ''}`;
  }
  if (evt.type === 'dedup') {
    const kept = evt.kept?.properties?.name || evt.kept?.id || 'existing';
    const dropped = evt.dropped?.properties?.name || evt.dropped?.id || 'candidate';
    return `dedup kept ${kept}, dropped ${dropped}`;
  }
  if (evt.message) {
    return evt.message;
  }
  return evt.type || 'event';
}

function formatMs(ms) {
  if (typeof ms !== 'number' || Number.isNaN(ms)) return '';
  if (ms < 1000) return `${Math.round(ms)}ms`;
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(seconds < 10 ? 1 : 0)}s`;
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;
  return `${minutes}m ${remaining.toFixed(0)}s`;
}

function formatTimestamp(iso) {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function formatMetrics(metrics) {
  if (!metrics || typeof metrics !== 'object') return '';
  const entries = Object.entries(metrics)
    .filter(([, value]) => value !== undefined && value !== null)
    .map(([key, value]) => {
      const formatted = formatMetricValue(value);
      return formatted ? `${key}=${formatted}` : '';
    })
    .filter(Boolean);
  return entries.length ? entries.join(', ') : '';
}

function formatMetricValue(value) {
  if (Array.isArray(value)) {
    return value.length.toString();
  }
  if (typeof value === 'number' && !Number.isNaN(value)) {
    if (Number.isInteger(value)) return value.toString();
    return value.toFixed(2).replace(/\.00$/, '');
  }
  if (typeof value === 'boolean') {
    return value ? '1' : '0';
  }
  if (value && typeof value === 'object') {
    return '';
  }
  return value != null ? String(value) : '';
}

function renderMetricsChart() {
  const svg = elements.metricsChart;
  if (!svg) return;

  const history = state.metrics.history.slice(0, 10).reverse();
  const width = 320;
  const height = 120;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.innerHTML = '';

  if (!history.length) {
    return;
  }

  const gapValues = history.map((entry) => Number(entry.metrics?.gap_followups || 0));
  const dupValues = history.map((entry) => Number(entry.metrics?.duplicates_skipped || 0));
  const cacheValues = history.map((entry) => Number(entry.metrics?.cache_new_entries || 0));

  const maxValue = Math.max(1, ...gapValues, ...dupValues, ...cacheValues);
  const stepX = width / Math.max(history.length - 1, 1);

  const makePoints = (values) => values.map((value, index) => {
    const x = index * stepX;
    const y = height - (height * value) / maxValue;
    return `${x},${y}`;
  }).join(' ');

  const lineGap = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  lineGap.setAttribute('points', makePoints(gapValues));
  lineGap.setAttribute('fill', 'none');
  lineGap.setAttribute('stroke', '#facc15');
  lineGap.setAttribute('stroke-width', '2');
  svg.appendChild(lineGap);

  const lineDup = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  lineDup.setAttribute('points', makePoints(dupValues));
  lineDup.setAttribute('fill', 'none');
  lineDup.setAttribute('stroke', '#60a5fa');
  lineDup.setAttribute('stroke-width', '2');
  svg.appendChild(lineDup);

  const lineCache = document.createElementNS('http://www.w3.org/2000/svg', 'polyline');
  lineCache.setAttribute('points', makePoints(cacheValues));
  lineCache.setAttribute('fill', 'none');
  lineCache.setAttribute('stroke', '#34d399');
  lineCache.setAttribute('stroke-width', '2');
  svg.appendChild(lineCache);

  const baseline = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  baseline.setAttribute('x1', '0');
  baseline.setAttribute('y1', height - 1);
  baseline.setAttribute('x2', width);
  baseline.setAttribute('y2', height - 1);
  baseline.setAttribute('stroke', '#1f2937');
  baseline.setAttribute('stroke-width', '1');
  svg.insertBefore(baseline, svg.firstChild);
}

function renderIterationControl() {
  if (!elements.iterationInput) return;
  const value = Number.isFinite(state.iterationLimit) ? state.iterationLimit : DEFAULT_ITERATION_LIMIT;
  elements.iterationInput.value = value;
  if (state.currentSession) {
    state.sessionIterationLimits.set(state.currentSession, value);
  }
}

function updateLayoutToggleLabel() {
  if (!elements.layoutToggle) return;
  const labels = { balanced: '⇆', graph: '⇇' };
  const titles = {
    balanced: 'Balanced view',
    graph: 'Graph emphasis',
  };
  const mode = normalizeLayoutMode(state.layoutMode);
  state.layoutMode = mode;
  const label = labels[mode] || labels.balanced;
  const title = titles[mode] || titles.balanced;
  elements.layoutToggle.textContent = label;
  elements.layoutToggle.setAttribute('title', title);
  elements.layoutToggle.setAttribute('aria-label', title);
  elements.layoutToggle.setAttribute('data-mode', mode);
}

function applyLayoutClasses() {
  const appRoot = document.getElementById('app');
  if (!appRoot) return;
  appRoot.classList.toggle('sidebar-collapsed', !!state.sidebarCollapsed);
  if (!state.sidebarCollapsed) {
    appRoot.classList.remove('sidebar-hover');
  }
  appRoot.classList.remove('layout-graph');
  if (state.layoutMode === 'graph') {
    appRoot.classList.add('layout-graph');
  }
  if (elements.collapseSidebar) {
    elements.collapseSidebar.setAttribute('aria-expanded', (!state.sidebarCollapsed).toString());
    const toggleTitle = state.sidebarCollapsed ? 'Expand conversation list' : 'Collapse conversation list';
    elements.collapseSidebar.setAttribute('title', toggleTitle);
    elements.collapseSidebar.setAttribute('aria-label', toggleTitle);
  }
  if (elements.sidebar) {
    elements.sidebar.classList.toggle('is-collapsed', !!state.sidebarCollapsed);
  }
  updateLayoutToggleLabel();
  if (state.sidebarCollapsed && elements.sidebar && elements.sidebar.matches(':hover')) {
    setSidebarPeek(true);
  } else if (!state.sidebarCollapsed) {
    setSidebarPeek(false);
  }
  renderGraph();
}

function setSidebarPeek(active) {
  const appRoot = document.getElementById('app');
  if (!appRoot) return false;
  const wasHovering = appRoot.classList.contains('sidebar-hover');
  if (active && state.sidebarCollapsed) {
    if (!wasHovering) {
      appRoot.classList.add('sidebar-hover');
      return true;
    }
    return false;
  }
  if (wasHovering) {
    appRoot.classList.remove('sidebar-hover');
    return true;
  }
  return false;
}

async function refreshGraphSnapshot(options = {}) {
  if (!elements.graphSummary) return;
  if (!state.activeGraphId) {
    elements.graphSummary.textContent = 'No knowledge graph connected to this session.';
    state.graph.nodes = new Map();
    state.graph.edges = new Map();
    state.graph.counts = { total_nodes: 0, total_edges: 0, returned_nodes: 0, returned_edges: 0 };
    state.graph.generatedAt = null;
    state.graph.graphId = null;
    if (elements.graphEmpty) {
      elements.graphEmpty.style.display = 'block';
      elements.graphEmpty.textContent = 'Select or create a graph to visualize knowledge.';
    }
    renderGraph();
    return;
  }
  if (options.showSpinner) {
    elements.graphSummary.textContent = 'Refreshing graph…';
  }
  try {
    const params = new URLSearchParams({ limit_nodes: '128', limit_edges: '256', graph_id: state.activeGraphId });
    const snapshot = await fetchJSON(`/graph/snapshot?${params.toString()}`);
    applyGraphSnapshot(snapshot);
    renderGraph();
  } catch (err) {
    console.warn('Failed to refresh graph', err);
    elements.graphSummary.textContent = 'Graph unavailable';
    if (elements.graphEmpty) {
      elements.graphEmpty.style.display = 'block';
      elements.graphEmpty.textContent = 'Unable to load graph snapshot.';
    }
  }
}

function ensureGraphStructures() {
  if (!(state.graph.nodes instanceof Map)) {
    const nodesMap = new Map();
    const existing = Array.isArray(state.graph.nodes) ? state.graph.nodes : [];
    existing.forEach((node) => {
      if (node && node.id) nodesMap.set(node.id, node);
    });
    state.graph.nodes = nodesMap;
  }
  if (!(state.graph.edges instanceof Map)) {
    const edgesMap = new Map();
    const existing = Array.isArray(state.graph.edges) ? state.graph.edges : [];
    existing.forEach((edge) => {
      if (edge && edge.source && edge.target) edgesMap.set(edgeKey(edge), edge);
    });
    state.graph.edges = edgesMap;
  }
  if (!(state.graphLayout instanceof Map)) {
    state.graphLayout = new Map();
  }
  if (!(state.graphLayoutPhysics instanceof Map)) {
    state.graphLayoutPhysics = new Map();
  }
  if (!(state.graphLayoutSmoothed instanceof Map)) {
    state.graphLayoutSmoothed = new Map();
  }
  if (!(state.graphLayoutPixels instanceof Map)) {
    state.graphLayoutPixels = new Map();
  }
  if (!(state.graphHighlights instanceof Map)) {
    state.graphHighlights = new Map();
  }
  if (!state.graph.counts) {
    state.graph.counts = { total_nodes: 0, total_edges: 0, returned_nodes: 0, returned_edges: 0 };
  }
}

function applyGraphSnapshot(snapshot) {
  ensureGraphStructures();
  const now = Date.now();
  const prevNodes = new Map(state.graph.nodes);
  const nodesMap = new Map();
  const edgesMap = new Map();
  state.graph.graphId = snapshot?.graph_id ?? state.activeGraphId ?? null;

  const nodes = Array.isArray(snapshot?.nodes) ? snapshot.nodes : [];
  nodes.forEach((node) => {
    if (!node || !node.id) return;
    nodesMap.set(node.id, {
      id: node.id,
      label: node.label || 'Concept',
      properties: { ...(node.properties || {}) },
    });
  });

  const edges = Array.isArray(snapshot?.edges) ? snapshot.edges : [];
  edges.forEach((edge) => {
    if (!edge || !edge.source || !edge.target) return;
    edgesMap.set(edgeKey(edge), {
      source: edge.source,
      target: edge.target,
      type: edge.type || 'RELATES_TO',
      properties: { ...(edge.properties || {}) },
    });
  });

  const counts = snapshot?.counts ? { ...snapshot.counts } : {
    total_nodes: nodesMap.size,
    total_edges: edgesMap.size,
    returned_nodes: nodesMap.size,
    returned_edges: edgesMap.size,
  };

  const highlights = new Map();
  if (state.graphHighlights instanceof Map) {
    for (const [id, ts] of state.graphHighlights.entries()) {
      if (nodesMap.has(id) && prevNodes.has(id)) {
        highlights.set(id, ts);
      }
    }
  }
  if (prevNodes.size) {
    for (const id of nodesMap.keys()) {
      if (!prevNodes.has(id)) {
        highlights.set(id, now);
      }
    }
  }

  const newLayout = new Map();
  if (state.graphLayout instanceof Map) {
    for (const [id, pos] of state.graphLayout.entries()) {
      if (nodesMap.has(id)) {
        newLayout.set(id, pos);
      }
    }
  }

  state.graph.nodes = nodesMap;
  state.graph.edges = edgesMap;
  state.graph.counts = counts;
  state.graph.generatedAt = typeof snapshot?.generated_at === 'number' ? snapshot.generated_at : (typeof snapshot?.generatedAt === 'number' ? snapshot.generatedAt : null);
  state.graphLayout = newLayout;
  state.graphHighlights = highlights;
}

function applyGraphEvents(events) {
  ensureGraphStructures();
  if (!Array.isArray(events) || !events.length) return false;
  let changed = false;
  for (const evt of events) {
    if (evt && evt.type === 'graph_upsert') {
      if (applyGraphUpsert(evt)) {
        changed = true;
      }
    }
  }
  if (changed) {
    renderGraph();
    scheduleGraphHighlightCleanup();
  }
  return changed;
}

function applyGraphUpsert(evt) {
  ensureGraphStructures();
  let changed = false;
  const now = Date.now();

  const nodes = Array.isArray(evt.nodes) ? evt.nodes : [];
  nodes.forEach((node) => {
    if (!node || !node.id) return;
    const existing = state.graph.nodes.get(node.id) || null;
    const merged = {
      id: node.id,
      label: node.label || existing?.label || 'Concept',
      properties: { ...(existing?.properties || {}), ...(node.properties || {}) },
    };
    state.graph.nodes.set(node.id, merged);
    state.graphHighlights.set(node.id, now);
    if (!existing) {
      changed = true;
    }
  });

  const edges = Array.isArray(evt.edges) ? evt.edges : [];
  edges.forEach((edge) => {
    if (!edge || !edge.source || !edge.target) return;
    const key = edgeKey(edge);
    const existing = state.graph.edges.get(key) || null;
    const merged = {
      source: edge.source,
      target: edge.target,
      type: edge.type || existing?.type || 'RELATES_TO',
      properties: { ...(existing?.properties || {}), ...(edge.properties || {}) },
    };
    state.graph.edges.set(key, merged);
    if (!existing) {
      changed = true;
    }
  });

  if (nodes.length || edges.length) {
    state.graph.counts.total_nodes = Math.max(state.graph.counts.total_nodes || 0, state.graph.nodes.size);
    state.graph.counts.total_edges = Math.max(state.graph.counts.total_edges || 0, state.graph.edges.size);
    state.graph.counts.returned_nodes = state.graph.nodes.size;
    state.graph.counts.returned_edges = state.graph.edges.size;
    state.graph.generatedAt = now / 1000;
  }

  return changed;
}

function edgeKey(edge) {
  const type = edge?.type || 'RELATES_TO';
  return `${edge.source}->${edge.target}:${type}`;
}

function scheduleGraphHighlightCleanup() {
  if (state.graphHighlightTimer) return;
  state.graphHighlightTimer = setTimeout(() => {
    state.graphHighlightTimer = null;
    renderGraph();
  }, 3000);
}

function renderGraph() {
  if (!elements.graphView) return;
  ensureGraphStructures();

  const svg = elements.graphView;
  while (svg.firstChild) svg.removeChild(svg.firstChild);

  const allNodes = Array.from(state.graph.nodes.values());
  const allEdges = Array.from(state.graph.edges.values());
  const counts = state.graph.counts || {};
  const totalNodes = counts.total_nodes ?? allNodes.length;
  const totalEdges = counts.total_edges ?? allEdges.length;
  const summaryParts = [`${totalNodes} nodes`, `${totalEdges} edges`];
  if (state.graph.generatedAt) {
    const refreshed = new Date(state.graph.generatedAt * 1000).toLocaleTimeString();
    summaryParts.push(`updated ${refreshed}`);
  }
  elements.graphSummary.textContent = summaryParts.join(' · ');

  const now = Date.now();
  const highlightSet = new Set();
  let hadExpiry = false;
  state.graphHighlights.forEach((ts, id) => {
    if (now - ts <= GRAPH_HIGHLIGHT_MS) {
      highlightSet.add(id);
    } else {
      state.graphHighlights.delete(id);
      hadExpiry = true;
    }
  });
  if ((state.graphHighlights.size && !state.graphHighlightTimer) || hadExpiry) {
    scheduleGraphHighlightCleanup();
  }

  const degree = new Map();
  allEdges.forEach((edge) => {
    degree.set(edge.source, (degree.get(edge.source) || 0) + 1);
    degree.set(edge.target, (degree.get(edge.target) || 0) + 1);
  });

  const query = (state.graphFilter.query || '').trim().toLowerCase();
  const mode = state.graphFilter.mode || 'all';

  let filteredNodes = allNodes.slice();
  if (mode === 'recent') {
    filteredNodes = filteredNodes.filter((node) => highlightSet.has(node.id));
  } else if (mode === 'connected') {
    filteredNodes = filteredNodes.filter((node) => degree.get(node.id));
  }

  const matchSet = new Set();
  if (query) {
    filteredNodes = filteredNodes.filter((node) => {
      const label = formatNodeLabel(node).toLowerCase();
      const props = Object.values(node.properties || {}).join(' ').toLowerCase();
      const haystack = `${label} ${node.id.toLowerCase()} ${props}`;
      const matched = haystack.includes(query);
      if (matched) matchSet.add(node.id);
      return matched;
    });
  } else {
    filteredNodes.forEach((node) => matchSet.add(node.id));
  }

  const nodeSet = new Set(filteredNodes.map((node) => node.id));
  const filteredEdges = allEdges.filter((edge) => nodeSet.has(edge.source) && nodeSet.has(edge.target));

  if (elements.graphEmpty) {
    if (!filteredNodes.length) {
      elements.graphEmpty.style.display = 'block';
      elements.graphEmpty.textContent = allNodes.length ? 'No nodes match filters.' : 'No nodes yet. Send a message to create concepts.';
    } else {
      elements.graphEmpty.style.display = 'none';
    }
  }

  if (!filteredNodes.length) {
    return;
  }

  const width = svg.clientWidth || (svg.parentElement ? svg.parentElement.clientWidth : 360) || 360;
  const height = svg.clientHeight || 320;
  const viewWidth = Math.max(width, 320);
  const viewHeight = Math.max(height, 280);
  svg.setAttribute('viewBox', `0 0 ${viewWidth} ${viewHeight}`);

  const referenceArea = 360 * 320;
  const layoutScale = Math.max(0.6, Math.min(1.6, Math.sqrt((viewWidth * viewHeight) / referenceArea)));
  const layout = computeGraphLayout(allNodes, allEdges, layoutScale);
  state.graphLayout = layout;
  const smoothedLayout = smoothGraphLayout(layout);

  const positions = filteredNodes.map((node) => {
    const pos = smoothedLayout.get(node.id) || layout.get(node.id) || { x: 0.5, y: 0.5 };
    return { node, x: pos.x, y: pos.y };
  });

  const minX = Math.min(...positions.map((p) => p.x));
  const maxX = Math.max(...positions.map((p) => p.x));
  const minY = Math.min(...positions.map((p) => p.y));
  const maxY = Math.max(...positions.map((p) => p.y));
  const spanX = Math.max(maxX - minX, 0.01);
  const spanY = Math.max(maxY - minY, 0.01);
  const pad = 40;
  const innerWidth = Math.max(viewWidth - pad * 2, 40);
  const innerHeight = Math.max(viewHeight - pad * 2, 40);

  const posById = new Map();
  const previousPixels = state.graphLayoutPixels instanceof Map ? state.graphLayoutPixels : new Map();
  const nextPixels = new Map();
  positions.forEach((entry) => {
    const normX = (entry.x - minX) / spanX;
    const normY = (entry.y - minY) / spanY;
    const sx = pad + normX * innerWidth;
    const sy = pad + normY * innerHeight;
    posById.set(entry.node.id, { ...entry, sx, sy });
    nextPixels.set(entry.node.id, { sx, sy });
  });
  state.graphLayoutPixels = nextPixels;

  const layoutModeFactor = state.layoutMode === 'graph' ? 0.9 : 1;
  const baseRadius = Math.min(innerWidth, innerHeight) / Math.max(Math.sqrt(filteredNodes.length) * 3.2, 6);
  const radius = Math.max(8, Math.min(24, (baseRadius / layoutScale) * layoutModeFactor));
  const dimEdges = Boolean(query);

  const make = (name) => document.createElementNS('http://www.w3.org/2000/svg', name);

  const defs = make('defs');
  const existingShadowId = 'graphNodeShadow';
  const filter = make('filter');
  filter.setAttribute('id', existingShadowId);
  filter.setAttribute('x', '-40%');
  filter.setAttribute('y', '-40%');
  filter.setAttribute('width', '180%');
  filter.setAttribute('height', '180%');
  const dropShadow = make('feDropShadow');
  dropShadow.setAttribute('dx', '0');
  dropShadow.setAttribute('dy', '2');
  dropShadow.setAttribute('stdDeviation', '2.2');
  dropShadow.setAttribute('flood-color', '#0f172a');
  dropShadow.setAttribute('flood-opacity', '0.75');
  filter.appendChild(dropShadow);
  defs.appendChild(filter);
  svg.appendChild(defs);

  filteredEdges.forEach((edge) => {
    const src = posById.get(edge.source);
    const dst = posById.get(edge.target);
    if (!src || !dst) return;
    const line = make('line');
    line.setAttribute('x1', src.sx);
    line.setAttribute('y1', src.sy);
    line.setAttribute('x2', dst.sx);
    line.setAttribute('y2', dst.sy);
    line.setAttribute('stroke', '#1e3a8a');
    line.setAttribute('stroke-width', '1.4');
    line.setAttribute('stroke-linecap', 'round');
    line.classList.add('graph-edge');
    if (highlightSet.has(edge.source) || highlightSet.has(edge.target) || (query && (matchSet.has(edge.source) || matchSet.has(edge.target)))) {
      line.classList.add('edge-highlight');
    } else if (dimEdges) {
      line.classList.add('edge-dim');
    }
    svg.appendChild(line);
  });

  positions.forEach((entry) => {
    const { node } = entry;
    const point = posById.get(node.id);
    if (!point) return;
    const group = make('g');
    group.setAttribute('data-node-id', node.id);
    group.setAttribute('class', 'node-group');
    group.setAttribute('transform', `translate(${point.sx}, ${point.sy})`);
    group.setAttribute('aria-label', formatNodeLabel(node));

    const previous = previousPixels.get(node.id);
    if (typeof group.animate === 'function') {
      if (previous) {
        group.animate(
          [
            { transform: `translate(${previous.sx}px, ${previous.sy}px)` },
            { transform: `translate(${point.sx}px, ${point.sy}px)` },
          ],
          { duration: 320, easing: 'cubic-bezier(0.22, 1, 0.36, 1)', fill: 'both' }
        );
      } else {
        group.animate(
          [
            { transform: `translate(${point.sx}px, ${point.sy}px) scale(0.72)`, opacity: 0 },
            { transform: `translate(${point.sx}px, ${point.sy}px) scale(1)`, opacity: 1 },
          ],
          { duration: 260, easing: 'cubic-bezier(0.16, 1, 0.3, 1)', fill: 'both' }
        );
      }
    } else if (!previous) {
      group.classList.add('node-enter');
    }

    const circle = make('circle');
    circle.setAttribute('cx', '0');
    circle.setAttribute('cy', '0');
    circle.setAttribute('r', radius);
    circle.setAttribute('fill', '#111f2e');
    circle.setAttribute('stroke', '#2563eb');
    circle.setAttribute('stroke-width', '1.6');
    circle.setAttribute('filter', 'url(#graphNodeShadow)');
    circle.classList.add('node-circle');
    const isHighlighted = highlightSet.has(node.id) || (query && matchSet.has(node.id));
    if (isHighlighted) {
      circle.classList.add('node-highlight');
    } else if (query) {
      circle.setAttribute('opacity', '0.35');
    }
    group.appendChild(circle);

    const text = make('text');
    text.setAttribute('x', '0');
    text.setAttribute('y', radius + 12);
    text.setAttribute('text-anchor', 'middle');
    text.setAttribute('fill', '#cbd5f5');
    text.setAttribute('font-size', '11');
    text.classList.add('node-label');
    text.textContent = formatNodeLabel(node);
    if (query && !matchSet.has(node.id)) {
      text.setAttribute('opacity', '0.45');
    }
    group.appendChild(text);

    svg.appendChild(group);
  });
}

function computeGraphLayout(allNodes, edges, scale = 1) {
  if (!allNodes.length) {
    return new Map();
  }
  if (!(state.graphLayoutPhysics instanceof Map)) {
    state.graphLayoutPhysics = new Map();
  }
  const physics = state.graphLayoutPhysics;
  const nodeIds = new Set(allNodes.map((node) => node.id));
  physics.forEach((_, id) => {
    if (!nodeIds.has(id)) {
      physics.delete(id);
    }
  });

  const adjacency = new Map();
  edges.forEach((edge) => {
    if (!edge || !edge.source || !edge.target) return;
    if (!adjacency.has(edge.source)) adjacency.set(edge.source, new Set());
    if (!adjacency.has(edge.target)) adjacency.set(edge.target, new Set());
    adjacency.get(edge.source).add(edge.target);
    adjacency.get(edge.target).add(edge.source);
  });

  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const nodeCount = allNodes.length;
  const nodes = allNodes.map((node, index) => {
    let body = physics.get(node.id);
    if (!body) {
      const radius = 0.28 + (index / Math.max(nodeCount - 1, 1)) * 0.32;
      const angle = index * goldenAngle;
      body = {
        x: 0.5 + radius * Math.cos(angle),
        y: 0.5 + radius * Math.sin(angle),
        vx: 0,
        vy: 0,
      };
      physics.set(node.id, body);
    }
    const neighbors = adjacency.get(node.id);
    const mass = 1 + Math.min(4, neighbors ? neighbors.size : 0) * 0.35;
    return {
      id: node.id,
      node,
      body,
      mass,
      fx: 0,
      fy: 0,
    };
  });

  const indexById = new Map(nodes.map((entry, idx) => [entry.id, idx]));
  const sizeFactor = Math.sqrt(nodeCount);
  const areaScale = Math.max(0.6, Math.min(scale, 1.8));
  const idealLength = Math.max(0.18, (areaScale * 0.8) / (sizeFactor + 0.35));
  const repelStrength = (idealLength * idealLength) * 0.85;
  const attractStrength = idealLength * 0.55;
  const gravityStrength = idealLength * 0.12;
  const iterations = Math.min(160, 50 + nodeCount * 6);
  const damping = 0.86;

  for (let iter = 0; iter < iterations; iter++) {
    nodes.forEach((entry) => {
      entry.fx = 0;
      entry.fy = 0;
    });

    for (let i = 0; i < nodes.length; i++) {
      const a = nodes[i];
      const bodyA = a.body;
      for (let j = i + 1; j < nodes.length; j++) {
        const b = nodes[j];
        const bodyB = b.body;
        let dx = bodyA.x - bodyB.x;
        let dy = bodyA.y - bodyB.y;
        const distSq = dx * dx + dy * dy + 1e-4;
        const dist = Math.sqrt(distSq);
        const force = repelStrength / distSq;
        const fx = (dx / dist) * force;
        const fy = (dy / dist) * force;
        a.fx += fx;
        a.fy += fy;
        b.fx -= fx;
        b.fy -= fy;
      }
    }

    edges.forEach((edge) => {
      const ai = indexById.get(edge.source);
      const bi = indexById.get(edge.target);
      if (ai === undefined || bi === undefined) return;
      const a = nodes[ai];
      const b = nodes[bi];
      const bodyA = a.body;
      const bodyB = b.body;
      let dx = bodyA.x - bodyB.x;
      let dy = bodyA.y - bodyB.y;
      const dist = Math.hypot(dx, dy) || 1e-4;
      const spring = (dist - idealLength) * attractStrength;
      const fx = (dx / dist) * spring;
      const fy = (dy / dist) * spring;
      a.fx -= fx;
      a.fy -= fy;
      b.fx += fx;
      b.fy += fy;
    });

    const progress = iter / Math.max(iterations, 1);
    const maxStep = idealLength * (0.65 + (1 - progress) * 0.45);
    nodes.forEach((entry) => {
      const { body, mass } = entry;
      const pullX = (0.5 - body.x) * gravityStrength;
      const pullY = (0.5 - body.y) * gravityStrength;
      entry.fx += pullX;
      entry.fy += pullY;

      body.vx = (body.vx + entry.fx / mass) * damping;
      body.vy = (body.vy + entry.fy / mass) * damping;
      body.x += Math.max(-maxStep, Math.min(maxStep, body.vx));
      body.y += Math.max(-maxStep, Math.min(maxStep, body.vy));
      body.x = Math.min(0.96, Math.max(0.04, body.x));
      body.y = Math.min(0.96, Math.max(0.04, body.y));
    });
  }

  const layout = new Map();
  nodes.forEach((entry) => {
    const { body } = entry;
    physics.set(entry.id, body);
    layout.set(entry.id, { x: body.x, y: body.y });
  });
  return layout;
}

function smoothGraphLayout(layout) {
  if (!(state.graphLayoutSmoothed instanceof Map)) {
    state.graphLayoutSmoothed = new Map();
  }
  const smoothed = new Map();
  layout.forEach((pos, id) => {
    const prev = state.graphLayoutSmoothed.get(id);
    if (prev) {
      const blend = 0.25;
      const sx = prev.x + (pos.x - prev.x) * blend;
      const sy = prev.y + (pos.y - prev.y) * blend;
      smoothed.set(id, { x: sx, y: sy });
    } else {
      smoothed.set(id, { x: pos.x, y: pos.y });
    }
  });
  state.graphLayoutSmoothed = smoothed;
  return smoothed;
}

function formatNodeLabel(node) {
  const name = (node?.properties && node.properties.name) || node?.id || 'node';
  if (name.length <= 18) return name;
  return `${name.slice(0, 15)}…`;
}

document.addEventListener('DOMContentLoaded', initialize);
