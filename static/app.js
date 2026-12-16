let currentMatch = null;
let pollInterval = null;
let proceedTimer = null;
let matchTimer = null;

async function loadUser() {
    const res = await fetch('/api/me');
    const user = await res.json();
    document.getElementById('userInfo').textContent = user.username;
    let badgesHtml = '';
    if (user.badges && user.badges.length) {
        badgesHtml = '<div class="badges">' + user.badges.map(b => `<span class="badge">${b}</span>`).join('') + '</div>';
    }
    let socials = '';
    if (user.social_x) socials += `<div style="margin-top:6px;font-size:13px;color:#94a3b8;">X: @${user.social_x}</div>`;
    if (user.social_discord) socials += `<div style="font-size:13px;color:#94a3b8;">Discord: ${user.social_discord}</div>`;
    document.getElementById('playerCard').innerHTML = `
        <div class="username">${user.username}</div>
        <div class="rating">${user.rating}</div>
        <div class="division">Division ${user.division}</div>
        <div class="stats">
            <span>${user.wins}W</span> <span>${user.draws}D</span> <span>${user.losses}L</span>
            <span>Streak: ${user.win_streak}</span>
        </div>
        ${badgesHtml}
        ${socials}
    `;
}

async function loadLeaderboard() {
    const res = await fetch('/api/leaderboard');
    const players = await res.json();
    document.getElementById('leaderboard').innerHTML = players.map(p => `
        <div class="leaderboard-row">
            <div class="rank">${p.rank}</div>
            <div class="name">${p.username}</div>
            <div class="division">Div ${p.division}</div>
            <div class="rating">${p.rating}</div>
        </div>
    `).join('');
}

async function checkQueue() {
    const res = await fetch('/api/queue/status');
    const data = await res.json();
    if (data.match) showMatch(data.match);
    else if (data.in_queue) showQueue();
    else hideAll();
}

function showQueue() {
    document.getElementById('queueBtn').style.display = 'none';
    document.getElementById('leaveBtn').style.display = 'block';
    document.getElementById('queueStatus').style.display = 'block';
    document.getElementById('matchPanel').style.display = 'none';
    fetch('/api/tips').then(r => r.json()).then(d => {
        document.getElementById('tipText').textContent = d.tip;
    });
}

function showMatch(match) {
    currentMatch = match;
    document.getElementById('queueBtn').style.display = 'none';
    document.getElementById('leaveBtn').style.display = 'none';
    document.getElementById('queueStatus').style.display = 'none';
    document.getElementById('matchPanel').style.display = 'block';
    if (match.status === 'pending' || match.status === 'proceeding') {
        document.getElementById('proceedPanel').style.display = 'block';
        document.getElementById('chatPanel').style.display = 'none';
        startProceedTimer();
    } else if (match.status === 'active') {
        document.getElementById('proceedPanel').style.display = 'none';
        document.getElementById('chatPanel').style.display = 'block';
        const notice = match.code_sender
            ? 'You are sending the code. Create a Friend Match and paste the code here.'
            : 'Waiting for opponent to send the code.';
        document.getElementById('codeNotice').textContent = notice;
        startMatchTimer();
        loadMessages();
    }
}

function hideAll() {
    document.getElementById('queueBtn').style.display = 'block';
    document.getElementById('leaveBtn').style.display = 'none';
    document.getElementById('queueStatus').style.display = 'none';
    document.getElementById('matchPanel').style.display = 'none';
    clearInterval(proceedTimer);
    clearInterval(matchTimer);
}

function startProceedTimer() {
    let time = 6;
    document.getElementById('proceedTimer').textContent = time;
    clearInterval(proceedTimer);
    proceedTimer = setInterval(() => {
        time--;
        document.getElementById('proceedTimer').textContent = time;
        if (time <= 0) {
            clearInterval(proceedTimer);
            hideAll();
        }
    }, 1000);
}

function startMatchTimer() {
    let time = 20 * 60;
    clearInterval(matchTimer);
    matchTimer = setInterval(() => {
        time--;
        const mins = Math.floor(time / 60);
        const secs = time % 60;
        document.getElementById('matchTimer').textContent = `${mins.toString().padStart(2,'0')}:${secs.toString().padStart(2,'0')}`;
        if (time <= 0) clearInterval(matchTimer);
    }, 1000);
}

async function loadMessages() {
    if (!currentMatch) return;
    const res = await fetch(`/api/match/${currentMatch.id}/messages`);
    const messages = await res.json();
    document.getElementById('chatMessages').innerHTML = messages.map(m => `
        <div class="chat-message ${m.is_system ? 'system' : ''}">
            <strong>${m.username}:</strong> ${m.message}
        </div>
    `).join('');
    const chat = document.getElementById('chatMessages');
    chat.scrollTop = chat.scrollHeight;
}

document.getElementById('queueBtn').onclick = async () => {
    await fetch('/api/queue', { method: 'POST' });
    checkQueue();
};

document.getElementById('leaveBtn').onclick = async () => {
    await fetch('/api/queue', { method: 'DELETE' });
    checkQueue();
};

document.getElementById('proceedBtn').onclick = async () => {
    if (!currentMatch) return;
    await fetch(`/api/match/${currentMatch.id}/proceed`, { method: 'POST' });
    clearInterval(proceedTimer);
};

document.getElementById('sendBtn').onclick = async () => {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();
    if (!message || !currentMatch) return;
    await fetch(`/api/match/${currentMatch.id}/messages`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ message })
    });
    input.value = '';
    loadMessages();
};

document.getElementById('chatInput').onkeypress = (e) => {
    if (e.key === 'Enter') document.getElementById('sendBtn').click();
};

document.getElementById('submitResultBtn').onclick = async () => {
    if (!currentMatch) return;
    const s1 = parseInt(document.getElementById('score1').value) || 0;
    const s2 = parseInt(document.getElementById('score2').value) || 0;
    const fileInput = document.getElementById('screenshot');
    if (fileInput.files.length > 0) {
        const form = new FormData();
        form.append('file', fileInput.files[0]);
        await fetch(`/api/match/${currentMatch.id}/screenshot`, { method: 'POST', body: form });
    }
    const res = await fetch(`/api/match/${currentMatch.id}/result`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ score1: s1, score2: s2 })
    });
    if (res.ok) {
        alert('Result submitted. Rating updated.');
        location.reload();
    } else {
        alert('Failed to submit result');
    }
};

async function loadProfile() {
    const res = await fetch('/api/me');
    const user = await res.json();
    if (user.social_x) document.getElementById('socialX').value = user.social_x;
    if (user.social_discord) document.getElementById('socialDiscord').value = user.social_discord;
}

document.getElementById('saveProfileBtn').onclick = async () => {
    const data = {
        social_x: document.getElementById('socialX').value.trim(),
        social_discord: document.getElementById('socialDiscord').value.trim()
    };
    await fetch('/api/profile', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data)
    });
    alert('Profile saved');
    loadUser();
};

loadUser();
loadProfile();
loadLeaderboard();
checkQueue();
pollInterval = setInterval(checkQueue, 3000);


async function checkLeague() {
    const res = await fetch('/api/league/status');
    const data = await res.json();
    if (!data.open) {
        document.getElementById('leagueClosed').style.display = 'block';
        document.getElementById('queueBtn').style.display = 'none';
    }
}
checkLeague();


function playSound(type) {
    // Placeholder - can be replaced with real audio files later
    console.log('Sound:', type);
    // Example: new Audio('/static/sounds/' + type + '.mp3').play().catch(()=>{});
}


async function updateCountdown() {
    const res = await fetch('/api/league/countdown');
    const data = await res.json();
    const el = document.getElementById('countdown');
    if (!el) return;
    const mins = Math.floor(data.remaining / 60);
    const secs = data.remaining % 60;
    el.textContent = data.label + ' ' + mins + 'm ' + secs + 's';
    if (data.status === 'closed') {
        document.getElementById('leagueClosed').style.display = 'block';
        document.getElementById('queueBtn').style.display = 'none';
    }
}
setInterval(updateCountdown, 1000);
updateCountdown();


document.getElementById('disputeBtn')?.addEventListener('click', async () => {
    if (!currentMatch) return;
    if (confirm('Dispute this match?')) {
        await fetch(`/api/match/${currentMatch.id}/dispute`, { method: 'POST' });
        alert('Dispute raised. Admin will review.');
    }
});


function playSound(name) {
    const audio = new Audio('/static/sounds/' + name + '.mp3');
    audio.volume = 0.5;
    audio.play().catch(() => {});
}
