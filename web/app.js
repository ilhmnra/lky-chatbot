const form = document.querySelector('#ask-form');
const questionInput = document.querySelector('#question');
const ask = document.querySelector('#ask');
const messages = document.querySelector('#messages');
const status = document.querySelector('#status');
const reset = document.querySelector('#reset');
const exampleList = document.querySelector('#example-list');
const empty = document.querySelector('#empty');
const titles = {
  'trade-diversification': 'Trade after independence',
  'racial-conflict': 'The risk of communal conflict',
  'school-switch': 'The school transfer',
  'faith-before-security': 'A recollection of family life',
  'first-stroke': 'Two dates in a eulogy',
  'salary-follow-up': 'Recruiting public leaders',
  'digital-coalition': 'A small state and a digital coalition',
  'unpublished-letter': 'An unsupported private letter',
  'false-premise': 'Correcting a false premise',
  'career-advice': 'Choosing what to study',
  'missing-evidence': 'An unsupported quotation',
};
const labels = {
  documented: 'Historical reconstruction',
  interpretation: 'Interpretation',
  insufficient: 'Insufficient evidence',
};
let earlierQuestions = [];
let live = false;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function addTurn(question, answer, recorded = false) {
  empty.hidden = true;
  const item = element('article', 'turn');
  item.append(element('p', 'question', question));
  const angleLabel = answer.grounding_status === 'review_unavailable'
    ? 'Evidence check unavailable'
    : labels[answer.angle];
  const label = angleLabel + (recorded ? ' · Recorded' : '');
  item.append(element('p', 'answer-label', label));
  const sources = new Map(answer.sources.map((source, index) => [source.id, { ...source, index: index + 1 }]));
  for (const point of answer.points) {
    const paragraph = element('p', 'answer', point.text);
    const ids = point.source_ids.map(id => sources.get(id).index);
    if (ids.length) paragraph.append(element('span', 'references', ' [' + ids.join(', ') + ']'));
    item.append(paragraph);
  }
  if (sources.size) {
    const sourceNotes = element('details', 'source-notes');
    sourceNotes.append(element('summary', '', 'Sources · ' + sources.size));
    const list = element('ol', '');
    for (const source of sources.values()) {
      const entry = element('li', '');
      const link = element('a', '', source.title);
      link.href = source.url;
      entry.append(link, element('p', 'source-meta', source.date + ' · ' + source.publisher + ' · ' + source.kind));
      if (source.quote) entry.append(element('blockquote', '', source.quote));
      entry.append(element('p', 'source-meta', source.locator));
      const noteSpans = (answer.evidence || []).filter(anchor => anchor.source_id === source.id && anchor.field === 'note');
      if (noteSpans.length) {
        entry.append(element('p', 'source-meta', 'Passages used from the editorial source note'));
        for (const anchor of noteSpans) entry.append(element('blockquote', '', anchor.span));
      }
      list.append(entry);
    }
    sourceNotes.append(list);
    item.append(sourceNotes);
  }
  messages.append(item);
  item.scrollIntoView({ block: 'nearest' });
}

function clearChat() {
  for (const turn of messages.querySelectorAll('.turn, .recorded-context')) turn.remove();
  earlierQuestions = [];
  empty.hidden = false;
  questionInput.value = '';
  status.textContent = live ? '' : 'Replay a recorded chat or restart with a key to ask a new question.';
}

reset.addEventListener('click', clearChat);
form.addEventListener('submit', async event => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (!live || !question) return;
  ask.disabled = true;
  reset.disabled = true;
  for (const button of exampleList.querySelectorAll('button')) button.disabled = true;
  status.textContent = 'Searching the record and preparing an answer…';
  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question, previous_questions: earlierQuestions.slice(-2) }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    addTurn(question, result);
    earlierQuestions.push(question);
    if (questionInput.value.trim() === question) questionInput.value = '';
    status.textContent = '';
  } catch (error) {
    status.textContent = error.message || 'Live chat is unavailable. Please try again.';
  } finally {
    ask.disabled = false;
    reset.disabled = false;
    for (const button of exampleList.querySelectorAll('button')) button.disabled = false;
  }
});

async function setup() {
  ask.disabled = true;
  const [mode, examples] = await Promise.all(['/api/status', '/api/examples'].map(async url => {
    const response = await fetch(url);
    if (!response.ok) throw new Error('The local server could not start the chat.');
    return response.json();
  }));
  live = mode.live;
  ask.disabled = !live;
  clearChat();
  for (const item of examples.cases) {
    const button = element('button', 'example', titles[item.id]);
    button.type = 'button';
    button.addEventListener('click', () => {
      clearChat();
      if (item.previous_questions.length) {
        const original = examples.cases.find(row => row.question === item.previous_questions[0]);
        if (original) addTurn(original.question, original.result, true);
        else messages.append(element('p', 'recorded-context', 'Earlier question · ' + item.previous_questions[0]));
      }
      addTurn(item.question, item.result, true);
      earlierQuestions = [...item.previous_questions, item.question].slice(-2);
    });
    exampleList.append(button);
  }
  document.querySelector('#examples').hidden = !examples.cases.length;
}

setup().catch(error => { status.textContent = error.message; });
