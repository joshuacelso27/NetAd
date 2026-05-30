const form = document.getElementById('loginForm');
const emailInput = document.getElementById('emailInput');
const passwordInput = document.getElementById('passwordInput');
const emailError = document.getElementById('emailError');
const passwordError = document.getElementById('passwordError');
const loginBtn = document.getElementById('loginBtn');
const togglePw = document.getElementById('togglePw');
const dashboard = document.getElementById('dashboard');
const loginCard = document.getElementById('loginCard');
const logoutBtn = document.getElementById('logoutBtn');
const logsPage = document.getElementById('logsPage');
const logsTableBody = document.getElementById('logsTableBody');
const logoutBtn2 = document.getElementById('logoutBtn2');
const camFeed = document.getElementById('camFeed');
const cameraPlaceholder = document.getElementById('cameraPlaceholder');

let currentUser = null;
let motionOn = false;
let feedPaused = false;

function getFormattedDateTime(value = new Date()) {
  let hours = value.getHours();
  const minutes = String(value.getMinutes()).padStart(2, '0');
  const ampm = hours >= 12 ? 'PM' : 'AM';
  hours = hours % 12 || 12;
  return {
    time: `${hours}:${minutes} ${ampm}`,
    date: value.toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' }),
  };
}

async function apiFetch(url, options = {}) {
  const response = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message || 'Request failed');
  return data;
}

async function trackUserAction(actionDescription) {
  try {
    await apiFetch('/api/auth/track_action', {
      method: 'POST',
      body: JSON.stringify({ action: actionDescription }),
    });
    if (logsPage.classList.contains('show')) renderLogs(false);
  } catch (err) {
    console.error('Failed to report activity state:', err);
  }
}

const eyeOpen = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>`;
const eyeClosed = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>`;

togglePw.addEventListener('click', () => {
  const isPassword = passwordInput.type === 'password';
  passwordInput.type = isPassword ? 'text' : 'password';
  togglePw.innerHTML = isPassword ? eyeClosed : eyeOpen;
});

emailInput.addEventListener('input', () => {
  emailInput.classList.remove('error-field');
  emailError.classList.remove('show');
});

passwordInput.addEventListener('input', () => {
  passwordInput.classList.remove('error-field');
  passwordError.classList.remove('show');
});

function isValidEmail(val) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val.trim());
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  let valid = true;

  if (!isValidEmail(emailInput.value)) {
    emailInput.classList.add('error-field');
    emailError.classList.add('show');
    valid = false;
  }

  if (passwordInput.value.length < 8) {
    passwordInput.classList.add('error-field');
    passwordError.classList.add('show');
    valid = false;
  }

  if (!valid) return;

  loginBtn.classList.add('loading');
  loginBtn.disabled = true;

  try {
    const resData = await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({
        user: emailInput.value,
        password: passwordInput.value,
      }),
    });

    currentUser = resData.user;
    document.getElementById('adminEmail').textContent = `Email: ${currentUser.email}`;
    loginCard.style.display = 'none';
    dashboard.classList.add('show');
    startCamera();
    renderDashboardActivity();
  } catch (err) {
    emailInput.classList.add('error-field');
    passwordInput.classList.add('error-field');
    emailError.textContent = err.message || 'Invalid credentials.';
    emailError.classList.add('show');
    loginBtn.classList.remove('loading');
    loginBtn.disabled = false;
  }
});

async function handleLogout() {
  try {
    await apiFetch('/api/auth/logout', { method: 'POST', body: JSON.stringify({}) });
  } catch (err) {
    console.error('Session clearance exception:', err);
  }

  currentUser = null;
  logsPage.classList.remove('show');
  dashboard.classList.remove('show');
  loginCard.style.display = '';
  loginBtn.classList.remove('loading');
  loginBtn.disabled = false;
  emailInput.value = '';
  passwordInput.value = '';
}

logoutBtn.addEventListener('click', handleLogout);
logoutBtn2.addEventListener('click', handleLogout);

function toggleMotion() {
  motionOn = !motionOn;
  const alert = document.getElementById('motionAlert');
  alert.classList.toggle('show', motionOn);

  const statusText = motionOn ? 'Enabled Motion' : 'Disabled Motion';
  trackUserAction(statusText);

  if (motionOn) addActivity('Motion Detected - Camera 01');
}

function toggleFeed() {
  feedPaused = !feedPaused;
  const btn = document.querySelector('.cam-controls button:last-of-type');
  if (feedPaused) {
    camFeed.style.opacity = '0.35';
    btn.textContent = 'Resume Feed';
    trackUserAction('Paused Feed');
  } else {
    camFeed.style.opacity = '1';
    btn.textContent = 'Pause Feed';
    trackUserAction('Resumed Feed');
  }
}

async function startCamera() {
  try {
    const authCheck = await apiFetch('/api/stream/verify');
    if (authCheck.streamConfigured || document.body.dataset.streamConfigured === 'true') {
      camFeed.src = `/stream/cctv?t=${Date.now()}`;
      camFeed.style.display = 'block';
      cameraPlaceholder.style.display = 'none';
      return;
    }
    camFeed.style.display = 'none';
    cameraPlaceholder.style.display = 'flex';
  } catch (err) {
    console.error('Camera initialization failed:', err.message);
  }
}

function refreshDashboard() {
  startCamera();
  renderDashboardActivity();
  motionOn = false;
  feedPaused = false;
  document.getElementById('motionAlert').classList.remove('show');
  document.querySelector('.cam-controls button:last-of-type').textContent = 'Pause Feed';
  trackUserAction('Refreshed Dashboard');
}

function addActivity(msg) {
  const log = document.getElementById('activityLog');
  const now = new Date();
  const time = now.toTimeString().slice(0, 8);
  const entry = document.createElement('div');
  entry.textContent = `${time} - ${msg}`;
  if (log.firstChild && log.firstChild.textContent === 'No activity yet') log.innerHTML = '';
  log.prepend(entry);
}

async function renderDashboardActivity() {
  try {
    const devices = await apiFetch('/api/devices');
    const log = document.getElementById('activityLog');
    log.innerHTML = '';
    if (!devices.length) {
      log.innerHTML = '<div>No activity yet</div>';
      document.getElementById('adminIp').textContent = 'IP Address: waiting for agent';
      return;
    }
    document.getElementById('adminIp').textContent = `IP Address: ${devices[0].ip}`;
    devices.slice(0, 8).forEach((device) => {
      const ports = (device.openPorts || []).map((entry) => entry.port).join(', ') || 'no open ports';
      addActivity(`${device.name} (${device.ip}) - ${device.status} - ${ports}`);
    });
  } catch (err) {
    console.error('Dashboard activity fetch error:', err);
  }
}

function showLogs() {
  dashboard.classList.remove('show');
  logsPage.classList.add('show');
  trackUserAction('Opened Logs Page');
  renderLogs(false);
}

function showDashboard() {
  logsPage.classList.remove('show');
  dashboard.classList.add('show');
  trackUserAction('Returned to Camera Feed');
}

async function renderLogs(isManualClick = false) {
  try {
    if (isManualClick) await trackUserAction('Refreshed Monitoring Logs');
    const logs = await apiFetch('/api/logs');

    if (logs.length === 0) {
      logsTableBody.innerHTML = '<tr><td colspan="6">No logs yet</td></tr>';
      return;
    }

    logsTableBody.innerHTML = logs.map((log) => {
      const timestamp = log.time ? new Date(log.time) : new Date();
      const dt = getFormattedDateTime(timestamp);
      const action = log.action || '-';
      const warning = action.toLowerCase().includes('failed') || action.toLowerCase().includes('blocked');
      return `
        <tr>
          <td>${log.user || '-'}</td>
          <td>${dt.time}</td>
          <td>${action === 'Logged out' ? dt.time : '-'}</td>
          <td>${dt.date}</td>
          <td>${log.ip || '-'}</td>
          <td style="font-weight: ${warning ? '700' : 'normal'}; color: ${warning ? '#cc2222' : 'inherit'};">${action}</td>
        </tr>
      `;
    }).join('');
  } catch (err) {
    logsTableBody.innerHTML = `<tr><td colspan="6" style="color:red; font-weight:bold;">${err.message || 'Access Denied'}</td></tr>`;
  }
}

apiFetch('/api/auth/session')
  .then((data) => {
    if (!data.authenticated) return;
    currentUser = { email: data.email, role: data.role };
    document.getElementById('adminEmail').textContent = `Email: ${currentUser.email}`;
    loginCard.style.display = 'none';
    dashboard.classList.add('show');
    startCamera();
    renderDashboardActivity();
  })
  .catch(() => {});
