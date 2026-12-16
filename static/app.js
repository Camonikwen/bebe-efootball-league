let currentMatch = null;
let pollInterval = null;
let proceedTimer = null;
let matchTimer = null;

function playSound(name) {
    const audio = new Audio('/static/' + name + '.mp3');
    audio.volume = 0.6;
    audio.play().catch(function () {});
}

function addText(parent, className, text) {
    const node = document.createElement('div');
    if (className) node.className = className;
    node.textContent = text;
    parent.appendChild(node);
    return node;
}

async function loadUser() {
    const res = await fetch('/api/me');
    const user = await res.json();
    document.getElementById('userInfo').textContent = user.username;

    const card = document.getElementById('playerCard');
    card.innerHTML = '';

    addText(card, 'username', user.username);

    const rating = addText(card, 'points', String(user.rating));
    rating.style.fontSize = '48px';
    rating.style.fontWeight = '800';
    rating.style.color = '#3b82f6';
    rating.style.lineHeight = '1.1';
    rating.style.margin = '4px 0';

    addText(card, 'division', 'Division ' + user.division);

    const stats = document.createElement('div');
    stats.className = 'stats';
    stats.style.display = 'flex';
    stats.style.justifyContent = 'center';
    stats.style.flexWrap = 'wrap';
    stats.style.gap = '8px';
    stats.style.marginTop = '12px';

    const bits = [
        user.wins + 'W',
        user.draws + 'D',
        user.losses + 'L',
        'Streak ' + user.win_streak
    ];
    bits.forEach(function (label) {
        const chip = document.createElement('span');
        chip.textContent = label;
        chip.style.background = '#0f172a';
        chip.style.borderRadius = '999px';
        chip.style.padding = '6px 10px';
        chip.style.fontSize = '13px';
        stats.appendChild(chip);
    });
    card.appendChild(stats);

    if (user.social_x) addText(card, 'social', 'X: @' + user.social_x).style.cssText = 'margin-top:10px;font-size:13px;color:#94a3b8;';
    if (user.social_discord) addText(card, 'social', 'Discord: ' + user.social_discord).style.cssText = 'font-size:13px;color:#94a3b8;';
}

async function loadLeaderboard() {
    const res = await fetch('/api/leaderboard');
    const players = await res.json();
    const box = document.getElementById('leaderboard');
    box.innerHTML = '';

    players.forEach(function (p) {
        const row = document.createElement('div');
        row.className = 'leaderboard-row';
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.gap = '10px';
        row.style.padding = '12px 0';
        row.style.borderBottom = '1px solid #334155';
        row.style.overflow = 'hidden';

        const rank = document.createElement('div');
        rank.textContent = String(p.rank);
        rank.style.width = '28px';
        rank.style.flexShrink = '0';
        rank.style.fontWeight = '700';
        rank.style.color = '#94a3b8';

        const name = document.createElement('div');
        name.textContent = p.username;
        name.style.flex = '1';
        name.style.minWidth = '0';
        name.style.overflow = 'hidden';
        name.style.textOverflow = 'ellipsis';
        name.style.whiteSpace = 'nowrap';

        const division = document.createElement('div');
        division.textContent = 'Div ' + p.division;
        division.style.flexShrink = '0';
        division.style.width = '52px';
        division.style.color = '#94a3b8';
        division.style.fontSize = '13px';

        const rating = document.createElement('div');
        rating.textContent = String(p.rating);
        rating.style.flexShrink = '0';
        rating.style.width = '58px';
        rating.style.textAlign = 'right';
        rating.style.fontSize = '16px';
        rating.style.fontWeight = '700';
        rating.style.color = '#3b82f6';
        rating.style.lineHeight = '1';

        row.appendChild(rank);
        row.appendChild(name);
        row.appendChild(division);
        row.appendChild(rating);
        box.appendChild(row);
    });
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
}

function showMatch(match) {
    currentMatch = match;
    playSound('matchfound');
    document.getElementById('queueBtn').style.display = 'none';
    document.getElementById('leaveBtn').style.display = 'none';
    document.getElementById('queueStatus').style.display = 'none';
    document.getElementById('matchPanel').style.display = 'block';
    if (match.status === 'pending') {
        document.getElementById('proceedPanel').style.display = 'block';
        document.getElementById('chatPanel').style.display = 'none';
        startProceedTimer();
    } else if (match.status === 'active') {
        document.getElementById('proceedPanel').style.display = 'none';
        document.getElementById('chatPanel').style.display = 'block';
        document.getElementById('codeNotice').textContent = match.code_sender
            ? 'You are sending the code. Create a Friend Match and paste the code here.'
            : 'Waiting for opponent to send the code.';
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
    let time = 10;
    const el = document.getElementById('proceedTimer');
    if (el) el.textContent = time;
    clearInterval(proceedTimer);
    proceedTimer = setInterval(function () {
        time--;
        if (el) el.textContent = time;
        if (time <= 0) {
            clearInterval(proceedTimer);
            hideAll();
        }
    }, 1000);
}

function pad2(n) {
    return (n < 10 ? '0' : '') + n;
}

function startMatchTimer() {
    let time = 20 * 60;
    clearInterval(matchTimer);
    matchTimer = setInterval(function () {
        time--;
        const mins = Math.floor(time / 60);
        const secs = time % 60;
        const el = document.getElementById('matchTimer');
        if (el) el.textContent = pad2(mins) + ':' + pad2(secs);
        if (time <= 0) clearInterval(matchTimer);
    }, 1000);
}

async function loadMessages() {
    if (!currentMatch) return;
    const res = await fetch('/api/match/' + currentMatch.id + '/messages');
    const messages = await res.json();
    const box = document.getElementById('chatMessages');
    box.innerHTML = '';
    messages.forEach(function (m) {
        const line = document.createElement('div');
        line.className = 'chat-message' + (m.is_system ? ' system' : '');
        const who = document.createElement('strong');
        who.textContent = m.username + ': ';
        line.appendChild(who);
        line.appendChild(document.createTextNode(m.message));
        box.appendChild(line);
    });
    box.scrollTop = box.scrollHeight;
}

document.getElementById('queueBtn').onclick = async function () {
    await fetch('/api/queue', { method: 'POST' });
    checkQueue();
};

document.getElementById('leaveBtn').onclick = async function () {
    await fetch('/api/queue', { method: 'DELETE' });
    checkQueue();
};

document.getElementById('proceedBtn').onclick = async function () {
    if (!currentMatch) return;
    await fetch('/api/match/' + currentMatch.id + '/proceed', { method: 'POST' });
    clearInterval(proceedTimer);
    checkQueue();
};

const forfeitBtn = document.getElementById('forfeitBtn');
if (forfeitBtn) {
    forfeitBtn.addEventListener('click', async function () {
        if (!currentMatch) return;
        if (confirm('Forfeit this match? Your opponent will automatically get the win.')) {
            const res = await fetch('/api/match/' + currentMatch.id + '/forfeit', { method: 'POST' });
            if (res.ok) {
                alert('You forfeited. Opponent gets the win.');
                location.reload();
            }
        }
    });
}

document.getElementById('sendBtn').onclick = async function () {
    const input = document.getElementById('chatInput');
    const message = input.value.trim();
    if (!message || !currentMatch) return;
    await fetch('/api/match/' + currentMatch.id + '/messages', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: message })
    });
    playSound('message');
    input.value = '';
    loadMessages();
};

document.getElementById('chatInput').onkeypress = function (e) {
    if (e.key === 'Enter') document.getElementById('sendBtn').click();
};

document.getElementById('submitResultBtn').onclick = async function () {
    if (!currentMatch) return;
    const s1 = parseInt(document.getElementById('score1').value, 10) || 0;
    const s2 = parseInt(document.getElementById('score2').value, 10) || 0;
    const res = await fetch('/api/match/' + currentMatch.id + '/result', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ score1: s1, score2: s2 })
    });
    if (res.ok) {
        playSound('result');
        alert('Result submitted. Rating updated.');
        location.reload();
    } else {
        alert('Failed');
    }
};

async function loadProfile() {
    const res = await fetch('/api/me');
    const user = await res.json();
    if (user.social_x) document.getElementById('socialX').value = user.social_x;
    if (user.social_discord) document.getElementById('socialDiscord').value = user.social_discord;
}

document.getElementById('saveProfileBtn').onclick = async function () {
    const data = {
        social_x: document.getElementById('socialX').value.trim(),
        social_discord: document.getElementById('socialDiscord').value.trim()
    };
    await fetch('/api/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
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

async function updateCountdown() {
    const res = await fetch('/api/league/countdown');
    const data = await res.json();
    const el = document.getElementById('countdown');
    if (!el) return;
    const total = data.remaining || 0;
    const hours = Math.floor(total / 3600);
    const mins = Math.floor((total % 3600) / 60);
    if (data.status === 'open' && hours >= 20) {
        el.textContent = (data.phase ? data.phase + ' · ' : '') + 'League is open';
        return;
    }
    const clock = hours > 0 ? (hours + 'h ' + mins + 'm') : (mins + 'm');
    el.textContent = data.label + ' ' + clock;
}
setInterval(updateCountdown, 1000);
updateCountdown();