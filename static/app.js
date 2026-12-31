const dropZone = document.getElementById('dropZone');
const fileInput = document.getElementById('fileInput');
const fileInfo = document.getElementById('fileInfo');
const fileName = document.getElementById('fileName');
const fileSize = document.getElementById('fileSize');
const removeFile = document.getElementById('removeFile');
const textInput = document.getElementById('textInput');
const voiceSelect = document.getElementById('voiceSelect');
const generateBtn = document.getElementById('generateBtn');
const progressCard = document.getElementById('progressCard');
const progressFill = document.getElementById('progressFill');
const progressStatus = document.getElementById('progressStatus');
const resultCard = document.getElementById('resultCard');
const resultIcon = document.getElementById('resultIcon');
const resultText = document.getElementById('resultText');
const downloadBtn = document.getElementById('downloadBtn');
const newBtn = document.getElementById('newBtn');
const dropZoneHint = document.getElementById('dropZoneHint');
const fileError = document.getElementById('fileError');

let selectedFile = null;
let pollingId = null;

// Supported upload formats come from the backend so the UI matches what the
// running server can parse (DOC requires antiword).
let supportedExtensions = ['pdf', 'docx', 'txt'];

function formatLabels() {
  return supportedExtensions.map(ext => ext.toUpperCase()).join(', ');
}

function applySupportedExtensions(extensions) {
  if (Array.isArray(extensions) && extensions.length) {
    supportedExtensions = extensions.map(ext => String(ext).toLowerCase().replace(/^\./, ''));
  }
  fileInput.accept = supportedExtensions.map(ext => '.' + ext).join(',');
  dropZoneHint.textContent = 'Supports ' + formatLabels();
}

applySupportedExtensions();

fetch('/v1/formats')
  .then(r => r.ok ? r.json() : Promise.reject(new Error('Failed to load formats')))
  .then(data => applySupportedExtensions(data.extensions))
  .catch(e => console.log('Failed to load supported formats:', e));

// Load voices
fetch(`/v1/voices`)
  .then(r => r.json())
  .then(data => {
    voiceSelect.innerHTML = '<option value="">Select a voice…</option>';
    const enVoices = data.voices.filter(v => v.locale.startsWith('en'));
    const otherVoices = data.voices.filter(v => !v.locale.startsWith('en'));

    function addGroup(label, voices) {
      if (!voices.length) return;
      const optgroup = document.createElement('optgroup');
      optgroup.label = label;
      voices.forEach(v => {
        const opt = document.createElement('option');
        opt.value = v.name;
        opt.textContent = `${v.description} (${v.gender})`;
        if (v.name === 'en-US-AriaNeural') opt.selected = true;
        optgroup.appendChild(opt);
      });
      voiceSelect.appendChild(optgroup);
    }

    addGroup('🇺🇸 English', enVoices.filter(v => v.locale.startsWith('en-US')));
    addGroup('🇬🇧 English (UK)', enVoices.filter(v => v.locale.startsWith('en-GB')));
    addGroup('🌍 Other English', enVoices.filter(v => !v.locale.startsWith('en-US') && !v.locale.startsWith('en-GB')));
    addGroup('🌐 Other Languages', otherVoices);

    checkCanGenerate();
  })
  .catch((e) => {
    console.log('Failed to load voices:', e);
    voiceSelect.innerHTML = '<option value="">Failed to load voices</option>';
  });

// Drag & drop
dropZone.addEventListener('click', () => {
  if (!dropZone.classList.contains('disabled')) {
    fileInput.click();
  } else {
    alert('You cannot drop a file when text is entered. Please clear the text input first.');
  }
});
dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('dragover'); });
dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
dropZone.addEventListener('drop', e => {
  e.preventDefault();
  dropZone.classList.remove('dragover');
  if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener('change', () => {
  if (fileInput.files.length) handleFile(fileInput.files[0]);
});

function handleFile(file) {
  const ext = getFileExtension(file.name);
  if (!supportedExtensions.includes(ext)) {
    fileInput.value = '';
    showFileError('Unsupported file type. Supported formats: ' + formatLabels() + '.');
    return;
  }
  clearFileError();
  selectedFile = file;
  fileName.textContent = file.name;
  fileSize.textContent = formatSize(file.size);
  fileInfo.classList.add('show');
  dropZone.classList.add('has-file');
  textInput.value = '';
  textInput.disabled = true;
  textInput.placeholder = 'Text input is disabled when a file is selected';
  checkCanGenerate();
}

function getFileExtension(name) {
  const dot = name.lastIndexOf('.');
  return dot === -1 ? '' : name.slice(dot + 1).toLowerCase();
}

function showFileError(msg) {
  fileError.textContent = msg;
  fileError.classList.add('show');
}

function clearFileError() {
  fileError.textContent = '';
  fileError.classList.remove('show');
}

removeFile.addEventListener('click', (e) => {
  e.stopPropagation();
  selectedFile = null;
  fileInput.value = '';
  clearFileError();
  fileInfo.classList.remove('show');
  dropZone.classList.remove('has-file');
  textInput.disabled = false;
  textInput.placeholder = '';
  checkCanGenerate();
});

textInput.addEventListener('input', checkCanGenerate);
// disable dropzone when text is entered
textInput.addEventListener('input', () => {
  if (textInput.value.trim().length > 0) {
    dropZone.classList.toggle('disabled', true);
    clearFileError();
  } else {
    dropZone.classList.remove('disabled');
  }
});

function checkCanGenerate() {
  const hasText = textInput.value.trim().length > 0;
  const hasVoice = voiceSelect.value !== '';
  generateBtn.disabled = !(hasVoice && (selectedFile || hasText));
}

// Generate
generateBtn.addEventListener('click', async () => {
  progressCard.classList.add('show');
  resultCard.classList.remove('show', 'success', 'error');
  generateBtn.disabled = true;
  progressFill.style.width = '0%';
  progressStatus.textContent = 'Starting…';

  let res;
  if (selectedFile) {
    const formData = new FormData();
    formData.append('voice', voiceSelect.value);
    formData.append('file', selectedFile);
    res = await fetch(`/v1/tts`, { method: 'POST', body: formData });
  } else {
    res = await fetch(`/v1/tts`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: textInput.value.trim(), voice: voiceSelect.value }),
    });
  }

  try {
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Request failed');

    const taskId = data.task_id;
    pollStatus(taskId);
  } catch (err) {
    showError(err.message);
  }
});

function pollStatus(taskId) {
  pollingId = setInterval(async () => {
    try {
      const res = await fetch(`/v1/tts/status/${taskId}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Status failed');

      const pct = data.progress || 0;
      progressFill.style.width = pct + '%';

      if (data.status === 'done') {
        clearInterval(pollingId);
        pollingId = null;
        showDone(taskId);
      } else if (data.status === 'error') {
        clearInterval(pollingId);
        pollingId = null;
        showError(data.error || 'Unknown error');
      } else {
        let status = data.status;
        if (data.chunk !== undefined && data.total_chunks) {
          status += ` — chunk ${data.chunk}/${data.total_chunks}`;
        }
        progressStatus.textContent = status.charAt(0).toUpperCase() + status.slice(1);
      }
    } catch (err) {
      clearInterval(pollingId);
      pollingId = null;
      showError(err.message);
    }
  }, 1000);
}

function showDone(taskId) {
  progressCard.classList.remove('show');
  resultCard.classList.add('show', 'success');
  resultIcon.textContent = '✅';
  resultText.textContent = 'Speech generated successfully!';
  downloadBtn.href = `/v1/tts/file/${taskId}`;
  downloadBtn.download = 'speech.mp3';
  downloadBtn.style.display = 'inline-block';
}

function showError(msg) {
  clearInterval(pollingId);
  pollingId = null;
  progressCard.classList.remove('show');
  resultCard.classList.add('show', 'error');
  resultIcon.textContent = '❌';
  resultText.textContent = msg;
  downloadBtn.style.display = 'none';
  generateBtn.disabled = false;
}

newBtn.addEventListener('click', () => {
  resultCard.classList.remove('show', 'success', 'error');
  generateBtn.disabled = false;
  checkCanGenerate();
});

function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}
