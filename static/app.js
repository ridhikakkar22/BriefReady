
const $ = id => document.getElementById(id);

let data = null;
let answers = [];
let currentQuestion = null;
let currentPreview = null;

const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
}[char]));

async function apiRequest(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body)
  });

  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.detail || `Request failed (${response.status}).`);
  }

  return response;
}

// INPUT COUNTER
$('request').addEventListener('input', () => {
  $('count').textContent = $('request').value.length + ' / 12,000';
});

// ROUND 2: REQUIREMENT ANALYSIS
$('analyze').onclick = async () => {
  const requestText = $('request').value.trim();
  $('error').textContent = '';

  if (requestText.length < 15) {
    $('error').textContent = 'Please enter at least 15 characters.';
    return;
  }

  const button = $('analyze');
  button.disabled = true;
  button.textContent = 'Reviewing…';

  try {
    const response = await apiRequest('/api/analyze', {
      request: requestText
    });

    data = await response.json();
    answers = [];
    currentQuestion = null;
    currentPreview = null;

    render();
    await startClarification();

  } catch (error) {
    $('error').textContent = error.message + ' Check that the server is running.';
  } finally {
    button.disabled = false;
    button.textContent = 'Review request →';
  }
};

// RENDER ORIGINAL ANALYSIS
function render() {
  $('results').classList.remove('hidden');

  $('cc').textContent = (data.confirmed || []).length;
  $('uc').textContent = (data.unclear || []).length;
  $('mc').textContent = (data.missing || []).length;

  $('original').textContent = data.original_request;

  renderItems(
    'confirmed',
    data.confirmed,
    'No requirements could be confidently confirmed.'
  );

  renderItems(
    'unclear',
    data.unclear,
    'No listed vague terms detected; review manually.'
  );

  $('missing').innerHTML = (data.missing || []).map(item => `
    <div>
      <b>${esc(item.field)} · Missing</b>
      <p>${esc(item.question)}</p>
    </div>
  `).join('') || 'No missing fields detected.';

  $('deliverables').innerHTML = (data.deliverables || []).map((item, index) => `
    <label class="check">
      <input type="checkbox" id="d${index}">
      ${esc(item.item)}
    </label>
  `).join('');

  $('questions').innerHTML = (data.questions || []).map(question => `
    <li>${esc(question)}</li>
  `).join('') || '<li>Confirm whether more details are needed.</li>';

  $('fields').innerHTML = (data.brief || []).map((field, index) => `
    <div class="field">
      <label>${esc(field.label.toUpperCase())}</label>
      <textarea id="f${index}">${esc(field.value)}</textarea>
    </div>
  `).join('');

  $('notice').textContent = data.notice || '';

  $('results').scrollIntoView({ behavior: 'smooth' });
}

function renderItems(id, items, emptyMessage) {
  $(id).innerHTML = items.length
    ? items.map(item => `
        <div class="item">
          ${esc(item.text)}
          ${item.evidence ? `<span class="evidence">Original phrase: “${esc(item.evidence)}”</span>` : ''}
          ${item.why ? `<span class="evidence">${esc(item.why)}</span>` : ''}
        </div>
      `).join('')
    : `<p>${esc(emptyMessage)}</p>`;
}

// ROUND 3: SEQUENTIAL CLARIFICATION
async function startClarification() {
  $('clarification').classList.remove('hidden');
  $('previewSection').classList.add('hidden');

  $('clarifyAnswer').value = '';
  $('clarifyStatus').textContent = 'Preparing your first question…';

  await getNextQuestion();
}

async function getNextQuestion() {
  const button = $('submitAnswer');
  button.disabled = true;
  $('clarifyStatus').textContent = 'Loading next question…';

  try {
    const response = await apiRequest('/api/clarify', {
      analysis: data,
      answers: answers
    });

    const result = await response.json();

    if (result.complete) {
      currentQuestion = null;
      $('clarification').classList.add('hidden');
      $('previewSection').classList.remove('hidden');
      $('clarifyStatus').textContent = '';
      $('previewSection').scrollIntoView({ behavior: 'smooth' });
      return;
    }

    currentQuestion = result.question;

    $('clarifyProgress').textContent =
      `${answers.length} answer(s) recorded · ${result.remaining} question(s) remaining`;

    $('clarifyQuestion').textContent = result.question;
    $('clarifyAnswer').value = '';
    $('clarifyStatus').textContent = result.message || 'Please provide your answer.';

  } catch (error) {
    $('clarifyStatus').textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

$('submitAnswer').onclick = async () => {
  const answer = $('clarifyAnswer').value.trim();

  if (!currentQuestion) {
    $('clarifyStatus').textContent = 'No pending question.';
    return;
  }

  if (!answer) {
    $('clarifyStatus').textContent = 'Please enter an answer before continuing.';
    return;
  }

  answers.push({
    question: currentQuestion,
    answer: answer
  });

  await getNextQuestion();
};

// ROUND 3: GENERATE CONCEPT PREVIEW
$('generatePreview').onclick = async () => {
  const button = $('generatePreview');

  button.disabled = true;
  button.textContent = 'Generating concept…';
  $('previewError').textContent = '';
  $('previewContent').classList.add('hidden');

  try {
    const response = await apiRequest('/api/preview', {
      original_request: data.original_request,
      analysis: data,
      answers: answers
    });

    const result = await response.json();
    currentPreview = result.preview;

    renderPreview(currentPreview, result.notice);

    $('previewContent').classList.remove('hidden');
    $('previewContent').scrollIntoView({ behavior: 'smooth' });

  } catch (error) {
    $('previewError').textContent = error.message;
  } finally {
    button.disabled = false;
    button.textContent = 'Generate concept preview →';
  }
};

function renderPreview(preview, notice) {
  $('previewTitle').textContent = preview.title;
  $('previewTagline').textContent = preview.tagline;
  $('previewCTA').textContent = preview.call_to_action;
  $('previewNotice').textContent = notice || '';

  $('previewSections').innerHTML = (preview.sections || []).map(section => `
    <article class="concept-card">
      <h3>${esc(section.heading)}</h3>
      <p>${esc(section.description)}</p>
    </article>
  `).join('');

  $('approveScope').checked = false;
  $('buildStarter').disabled = true;
  $('buildStatus').textContent = '';
}

// EXPLICIT APPROVAL
$('approveScope').onchange = () => {
  $('buildStarter').disabled = !$('approveScope').checked;
};

// ROUND 3: APPROVAL-GATED ZIP BUILDER
$('buildStarter').onclick = async () => {
  if (!$('approveScope').checked || !currentPreview) {
    $('buildStatus').textContent = 'Please review and approve the concept first.';
    return;
  }

  const button = $('buildStarter');
  button.disabled = true;
  button.textContent = 'Building your starter ZIP…';
  $('buildStatus').textContent = 'Generating your files. Please wait…';

  try {
    const response = await apiRequest('/api/build', {
      approved: true,
      preview: currentPreview,
      original_request: data.original_request,
      answers: answers
    });

    const blob = await response.blob();
    const downloadUrl = URL.createObjectURL(blob);

    const link = document.createElement('a');
    link.href = downloadUrl;
    link.download = 'briefready-starter.zip';

    document.body.appendChild(link);
    link.click();
    link.remove();

    URL.revokeObjectURL(downloadUrl);

    $('buildStatus').textContent =
      'Your starter ZIP has been generated and downloaded successfully.';

  } catch (error) {
    $('buildStatus').textContent = error.message;
  } finally {
    button.disabled = !$('approveScope').checked;
    button.textContent = 'Approve & generate starter ZIP →';
  }
};

// ROUND 2: EDITABLE PROJECT BRIEF
function brief() {
  if (!data) return '';

  return 'BRIEFREADY — PROJECT BRIEF\n\n' +
    'ORIGINAL REQUEST\n' + data.original_request + '\n\n' +
    [...document.querySelectorAll('.field textarea')]
      .map(field =>
        field.previousElementSibling.textContent + '\n' + field.value
      ).join('\n\n') +
    '\n\nDELIVERABLES\n' +
    [...document.querySelectorAll('#deliverables label')]
      .map((item, index) =>
        ($('d' + index).checked ? '[x] ' : '[ ] ') + item.innerText
      ).join('\n') +
    '\n\nCLIENT QUESTIONS\n' +
    [...document.querySelectorAll('#questions li')]
      .map((item, index) => (index + 1) + '. ' + item.innerText)
      .join('\n') +
    '\n\n' + (data.notice || '');
}

// COPY FUNCTIONS
async function copy(text, button) {
  try {
    await navigator.clipboard.writeText(text);

    const oldText = button.textContent;
    button.textContent = 'Copied ✓';

    setTimeout(() => {
      button.textContent = oldText;
    }, 1300);

  } catch {
    alert('Clipboard blocked. Please select and copy manually.');
  }
}

$('copybrief').onclick = event => {
  copy(brief(), event.currentTarget);
};

$('copyq').onclick = event => {
  const questions = [...document.querySelectorAll('#questions li')]
    .map((item, index) => (index + 1) + '. ' + item.innerText)
    .join('\n');

  copy(questions, event.currentTarget);
};

// RESET EVERYTHING
$('reset').onclick = () => {
  data = null;
  answers = [];
  currentQuestion = null;
  currentPreview = null;

  $('request').value = '';
  $('count').textContent = '0 / 12,000';
  $('error').textContent = '';

  $('results').classList.add('hidden');
  $('clarification').classList.add('hidden');
  $('previewSection').classList.add('hidden');

  $('clarifyAnswer').value = '';
  $('previewContent').classList.add('hidden');
  $('previewError').textContent = '';
  $('buildStatus').textContent = '';

  $('approveScope').checked = false;
  $('buildStarter').disabled = true;

  window.scrollTo({ top: 0, behavior: 'smooth' });
};
