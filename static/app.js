var currentMatch = null;
var pollTimer = null;
var meName = '';
var meHasSocial = false;
var lastMatchKey = '';
var lastMsgId = 0;
var audioOn = false;
var sounds = {};

function say(text) {
    var node = document.getElementById('toast');
    if (!node) return;
    node.textContent = text;
    node.classList.remove('hidden');
    clearTimeout(say.timer);
    say.timer = setTimeout(function () { node.classList.add('hidden'); }, 3500);
}

function unlockAudio() {
    if (audioOn) return;
    audioOn = true;
    ['matchfound', 'message', 'result'].forEach(function (name) {
        var audio = new Audio('/static/' + name + '.mp3');
        audio.preload = 'auto';
        audio.volume = 0.7;
        sounds[name] = audio;
    });
}

function playSound(name) {
    unlockAudio();
    var audio = sounds[name];
    if (!audio) return;
    try {
        audio.currentTime = 0;
        var play = audio.play();
        if (play && play.catch) play.catch(function () {});
    } catch (err) {}
}

document.addEventListener('pointerdown', unlockAudio, { once: true });

function pad2(n) {
    n = Math.max(0, n);
    return (n < 10 ? '0' : '') + n;
}

function clock(total) {
    total = Math.max(0, total || 0);
    return pad2(Math.floor(total / 60)) + ':' + pad2(total % 60);
}

function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
}

function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
}

async function loadUser() {
    var res = await fetch('/api/me');
    var user = await res.json();
    meName = user.username;
    document.getElementById('userInfo').textContent = user.username;
    var card = document.getElementById('playerCard');
    clear(card);
    card.appendChild(el('div', 'username', user.username));
    card.appendChild(el('div', 'points', String(user.rating)));
    card.appendChild(el('div', 'division', 'Division ' + user.division));
    var stats = el('div', 'stats');
    [user.wins + 'W', user.draws + 'D', user.losses + 'L', 'Streak ' + user.win_streak, user.win_rate + '% win rate'].forEach(function (label) {
        stats.appendChild(el('span', 'chip', label));
    });
    card.appendChild(stats);
    if (user.badges && user.badges.length) {
        var box = el('div', 'badges');
        user.badges.forEach(function (b) { box.appendChild(el('span', 'badge', b)); });
        card.appendChild(box);
    }
    document.getElementById('socialX').value = user.social_x || '';
    document.getElementById('socialTiktok').value = user.social_tiktok || '';
    document.getElementById('socialWhatsapp').value = user.social_whatsapp || '';
    var preview = document.getElementById('squadPreview');
    if (user.squad) {
        preview.src = user.squad;
        preview.classList.remove('hidden');
    }
}

async function loadHistory() {
    var res = await fetch('/api/history');
    var rows = await res.json();
    var box = document.getElementById('history');
    clear(box);
    if (!rows.length) {
        box.appendChild(el('div', 'sub', 'No confirmed matches yet.'));
        return;
    }
    rows.forEach(function (m) {
        var line = el('div', 'row');
        var left = el('div', 'grow');
        left.appendChild(el('div', 'nm', m.result + ' vs ' + m.opponent));
        left.appendChild(el('div', 'sub', (m.your_score == null ? '-' : m.your_score) + ' - ' + (m.opp_score == null ? '-' : m.opp_score)));
        var delta = el('div', 'pts', (m.delta > 0 ? '+' : '') + m.delta);
        line.appendChild(left);
        line.appendChild(delta);
        box.appendChild(line);
    });
}

async function loadLeaderboard() {
    var res = await fetch('/api/leaderboard');
    var players = await res.json();
    var box = document.getElementById('leaderboard');
    clear(box);
    players.forEach(function (p) {
        var row = el('div', 'row player-row');
        row.appendChild(el('div', 'rank', String(p.rank)));
        var mid = el('div', 'grow');
        mid.appendChild(el('div', 'nm', p.username));
        var bits = [];
        if (p.social_x) bits.push('X @' + p.social_x);
        if (p.social_tiktok) bits.push('TikTok @' + p.social_tiktok);
        if (p.social_whatsapp) bits.push('WhatsApp ' + p.social_whatsapp);
        if (bits.length) mid.appendChild(el('div', 'sub', bits.join(' · ')));
        row.appendChild(mid);
        row.appendChild(el('div', 'meta', 'Div ' + p.division));
        row.appendChild(el('div', 'pts', String(p.rating)));
        row.onclick = function () { openPlayer(p.username); };
        box.appendChild(row);
    });
}

async function openPlayer(name) {
    var res = await fetch('/api/player?name=' + encodeURIComponent(name));
    var user = await res.json();
    var hres = await fetch('/api/history?opponent=' + encodeURIComponent(name));
    var games = await hres.json();
    var body = document.getElementById('modalBody');
    clear(body);
    body.appendChild(el('div', 'username', user.username));
    body.appendChild(el('div', 'points', String(user.rating)));
    body.appendChild(el('div', 'division', 'Division ' + user.division));
    if (user.social_x) {
        var x = el('div', null, '');
        var a = el('a', 'link', 'X: @' + user.social_x);
        a.href = 'https://x.com/' + user.social_x;
        a.target = '_blank';
        x.appendChild(a);
        x.style.marginTop = '8px';
        body.appendChild(x);
    }
    if (user.social_tiktok) {
        var tt = el('div', null, '');
        var ta = el('a', 'link', 'TikTok: @' + user.social_tiktok);
        ta.href = 'https://www.tiktok.com/@' + user.social_tiktok;
        ta.target = '_blank';
        tt.appendChild(ta);
        tt.style.marginTop = '8px';
        body.appendChild(tt);
    }
    if (user.social_whatsapp) {
        var digits = String(user.social_whatsapp).replace(/\D/g, '');
        var wa = el('div', null, '');
        if (digits.length >= 8) {
            var waLink = el('a', 'link', 'WhatsApp: ' + user.social_whatsapp);
            waLink.href = 'https://wa.me/' + digits;
            waLink.target = '_blank';
            wa.appendChild(waLink);
        } else {
            wa.textContent = 'WhatsApp: ' + user.social_whatsapp;
        }
        wa.style.marginTop = '8px';
        body.appendChild(wa);
    }
    if (user.badges && user.badges.length) {
        var badges = el('div', 'badges');
        user.badges.forEach(function (b) { badges.appendChild(el('span', 'badge', b)); });
        body.appendChild(badges);
    }
    if (user.squad) {
        var img = el('img', 'squad');
        img.src = user.squad;
        img.alt = 'Squad';
        body.appendChild(img);
    } else {
        body.appendChild(el('p', 'sub', 'No squad uploaded.'));
    }
    body.appendChild(el('h3', null, 'Your matches vs ' + user.username));
    if (!games.length) body.appendChild(el('p', 'sub', 'None yet.'));
    games.forEach(function (m) {
        body.appendChild(el('div', 'msg', m.result + '  ' + m.your_score + '-' + m.opp_score + '  (' + (m.delta > 0 ? '+' : '') + m.delta + ')'));
    });
    document.getElementById('modal').style.display = 'block';
}

document.getElementById('closeModal').onclick = function () {
    document.getElementById('modal').style.display = 'none';
};

function showQueue() {
    document.getElementById('queueBtn').classList.add('hidden');
    document.getElementById('leaveBtn').classList.remove('hidden');
    document.getElementById('queueStatus').classList.remove('hidden');
    document.getElementById('matchPanel').classList.add('hidden');
}

function hideLobby() {
    document.getElementById('queueBtn').classList.remove('hidden');
    document.getElementById('leaveBtn').classList.add('hidden');
    document.getElementById('queueStatus').classList.add('hidden');
    document.getElementById('matchPanel').classList.add('hidden');
    currentMatch = null;
}

function badgeRow(list) {
    if (!list || !list.length) return null;
    var box = el('div', 'badges');
    list.forEach(function (b) { box.appendChild(el('span', 'badge', b)); });
    return box;
}

function fillOpponent(match, boxId) {
    var box = document.getElementById(boxId || 'opponentBox');
    clear(box);
    var yours = badgeRow(match.your_badges);
    if (yours) {
        box.appendChild(el('div', 'sub', 'Your badges'));
        box.appendChild(yours);
    }
    box.appendChild(el('div', 'username', match.opponent));
    box.appendChild(el('div', 'points', String(match.opponent_rating)));
    box.appendChild(el('div', 'division', 'Division ' + match.opponent_division));
    var theirs = badgeRow(match.opponent_badges);
    if (theirs) box.appendChild(theirs);
    var bits = [];
    if (match.opponent_x) bits.push('X @' + match.opponent_x);
    if (match.opponent_tiktok) bits.push('TikTok @' + match.opponent_tiktok);
    if (match.opponent_whatsapp) bits.push('WhatsApp ' + match.opponent_whatsapp);
    if (bits.length) box.appendChild(el('div', 'sub', bits.join(' · ')));
    if (match.opponent_squad) {
        var img = el('img', 'squad');
        img.src = match.opponent_squad;
        img.alt = 'Opponent squad';
        box.appendChild(img);
    }
}

function showMatch(match) {
    var key = match.id + ':' + match.status;
    if (key !== lastMatchKey) {
        if (match.status === 'pending' && !match.you_ready) playSound('matchfound');
        lastMatchKey = key;
        setTimeout(function () {
            var panel = document.getElementById('matchPanel');
            if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 60);
    }
    currentMatch = match;
    document.getElementById('queueBtn').classList.add('hidden');
    document.getElementById('leaveBtn').classList.add('hidden');
    document.getElementById('queueStatus').classList.add('hidden');
    document.getElementById('matchPanel').classList.remove('hidden');
    var pending = match.status === 'pending' && !match.both_ready;
    document.getElementById('proceedPanel').classList.toggle('hidden', !pending);
    document.getElementById('livePanel').classList.toggle('hidden', pending);
    if (pending) {
        document.getElementById('proceedTimer').textContent = String(match.proceed_left);
        var note = document.getElementById('proceedNote');
        var label = document.getElementById('proceedTimeLabel');
        if (note) note.textContent = 'Their name and rating stay hidden until you press Proceed. You have 45 seconds.';
        if (label) label.textContent = 'Time left to press Proceed';
        document.getElementById('beforeProceed').classList.toggle('hidden', !!match.you_ready);
        document.getElementById('afterProceed').classList.toggle('hidden', !match.you_ready);
        if (match.you_ready && match.opponent) fillOpponent(match, 'peekBox');
        return;
    }
    fillOpponent(match);
    document.getElementById('codeBanner').textContent = match.you_send_code
        ? 'You send the code. Create the Friend Match, then paste the code in the chat.'
        : 'Wait for the code in the chat, then join that Friend Match.';
    document.getElementById('matchTimer').textContent = clock(match.time_left);
    var reporting = match.status === 'active';
    var needYou = match.status === 'reported' && !match.you_reported;
    var waiting = match.status === 'reported' && match.you_reported;
    var disputed = match.status === 'disputed';
    document.getElementById('reportBox').classList.toggle('hidden', !reporting);
    document.getElementById('confirmBox').classList.toggle('hidden', !(needYou || waiting || disputed));
    document.getElementById('agreeBtn').classList.toggle('hidden', !needYou);
    document.getElementById('disputeBtn').classList.toggle('hidden', disputed || waiting);
    document.getElementById('forfeitBtn').classList.toggle('hidden', !reporting);
    var title = document.getElementById('confirmTitle');
    var text = document.getElementById('confirmText');
    if (needYou) {
        title.textContent = 'Opponent posted a score';
        text.textContent = 'Posted score is You ' + match.your_score + ' - ' + match.opp_score + ' Them. Agree, or dispute. ' + match.confirm_left + 's left, then it stands.';
    } else if (waiting) {
        title.textContent = 'Waiting for opponent';
        text.textContent = 'You posted ' + match.your_score + '-' + match.opp_score + '. If they do nothing, it stands in ' + match.confirm_left + 's.';
    } else if (disputed) {
        title.textContent = 'Disputed';
        text.textContent = 'Ratings are on hold until admin sets the score.';
    }
    var shot = document.getElementById('confirmShot');
    if (match.screenshot && (needYou || waiting || disputed)) {
        shot.src = match.screenshot;
        shot.classList.remove('hidden');
    } else {
        shot.classList.add('hidden');
    }
    if (match.status !== 'pending') loadMessages();
}

async function loadMessages() {
    if (!currentMatch) return;
    var res = await fetch('/api/match/' + currentMatch.id + '/messages');
    var messages = await res.json();
    if (!Array.isArray(messages)) return;
    var box = document.getElementById('chatMessages');
    var newest = messages.length ? messages[messages.length - 1].id : 0;
    if (newest > lastMsgId && lastMsgId !== 0) {
        var last = messages[messages.length - 1];
        if (last.username !== meName) playSound('message');
    }
    if (newest) lastMsgId = newest;
    clear(box);
    messages.forEach(function (m) {
        var line = el('div', 'msg' + (m.is_system ? ' system' : ''));
        if (!m.is_system) {
            var who = el('strong', null, m.username + ': ');
            line.appendChild(who);
        }
        line.appendChild(document.createTextNode(m.message));
        box.appendChild(line);
    });
    box.scrollTop = box.scrollHeight;
}

async function checkQueue() {
    try {
        var res = await fetch('/api/queue/status');
        var data = await res.json();
        if (!res.ok) return;
        if (data.match) showMatch(data.match);
        else if (data.in_queue) showQueue();
        else hideLobby();
        if (data.notices && data.notices.length) {
            data.notices.forEach(function (note) {
                if (note.indexOf('confirmed') !== -1 || note.indexOf('voided') !== -1) playSound('result');
                say(note);
            });
            loadUser();
            loadHistory();
            loadLeaderboard();
        }
    } catch (err) {}
}

async function rotateTip() {
    try {
        var res = await fetch('/api/tips');
        var data = await res.json();
        var node = document.getElementById('tipText');
        if (node && data.tip) node.textContent = data.tip;
    } catch (err) {}
}

function currentSocial() {
    return {
        social_x: document.getElementById('socialX').value.trim(),
        social_tiktok: document.getElementById('socialTiktok').value.trim(),
        social_whatsapp: document.getElementById('socialWhatsapp').value.trim()
    };
}

function socialLooksValid(s) {
    var x = (s.social_x || '').replace(/^@+/, '').replace(/[^A-Za-z0-9._]/g, '');
    var t = (s.social_tiktok || '').replace(/^@+/, '').replace(/[^A-Za-z0-9._]/g, '');
    var d = (s.social_whatsapp || '').replace(/\D/g, '');
    return x.length >= 2 || t.length >= 2 || d.length >= 8;
}

async function saveSocial(silent) {
    var res = await fetch('/api/profile', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(currentSocial())
    });
    var data = {};
    try { data = await res.json(); } catch (err) {}
    if (!res.ok) {
        if (!silent) say(data.error || 'X or TikTok needs 2 letters. WhatsApp needs 8 digits.');
        return data;
    }
    meHasSocial = true;
    if (data.social_x !== undefined) document.getElementById('socialX').value = data.social_x || '';
    if (data.social_tiktok !== undefined) document.getElementById('socialTiktok').value = data.social_tiktok || '';
    if (data.social_whatsapp !== undefined) document.getElementById('socialWhatsapp').value = data.social_whatsapp || '';
    return data;
}

document.getElementById('queueBtn').onclick = async function () {
    unlockAudio();
    var typed = currentSocial();
    if ((typed.social_x || typed.social_tiktok || typed.social_whatsapp) && socialLooksValid(typed)) {
        await saveSocial(true);
    }
    var res = await fetch('/api/queue', { method: 'POST' });
    var data = {};
    try { data = await res.json(); } catch (err) {}
    if (!res.ok && !data.match) {
        await new Promise(function (r) { setTimeout(r, 700); });
        res = await fetch('/api/queue', { method: 'POST' });
        data = {};
        try { data = await res.json(); } catch (err) {}
    }
    if (!res.ok) {
        if (data.match) {
            showMatch(data.match);
            return;
        }
        say(data.error || 'Could not queue. Wait a few seconds and press Find Match again.');
        return;
    }
    if (data.match) showMatch(data.match);
    else {
        showQueue();
        checkQueue();
    }
};

document.getElementById('leaveBtn').onclick = async function () {
    await fetch('/api/queue', { method: 'DELETE' });
    checkQueue();
};

document.getElementById('proceedBtn').onclick = async function () {
    unlockAudio();
    if (!currentMatch) return;
    var btn = document.getElementById('proceedBtn');
    btn.disabled = true;
    btn.textContent = 'Locking in...';
    var res = await fetch('/api/match/' + currentMatch.id + '/proceed', { method: 'POST' });
    var data = {};
    try { data = await res.json(); } catch (err) {}
    btn.disabled = false;
    btn.textContent = 'Proceed';
    if (data.match) {
        showMatch(data.match);
        return;
    }
    say(data.error || 'Could not lock in. Press Proceed again.');
    checkQueue();
};

document.getElementById('cancelBtn').onclick = async function () {
    if (!currentMatch || currentMatch.status !== 'pending') return;
    var btn = document.getElementById('cancelBtn');
    btn.disabled = true;
    var res = await fetch('/api/match/' + currentMatch.id + '/cancel', { method: 'POST' });
    var data = {};
    try { data = await res.json(); } catch (err) {}
    btn.disabled = false;
    if (data.match) {
        showMatch(data.match);
        btn.disabled = false;
        return;
    }
    currentMatch = null;
    checkQueue();
};

document.getElementById('sendBtn').onclick = async function () {
    var input = document.getElementById('chatInput');
    var message = input.value.trim();
    if (!message || !currentMatch) return;
    await fetch('/api/match/' + currentMatch.id + '/messages', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: message })
    });
    input.value = '';
    lastMsgId = 0;
    loadMessages();
};

document.getElementById('chatInput').onkeypress = function (e) {
    if (e.key === 'Enter') document.getElementById('sendBtn').click();
};

document.getElementById('submitResultBtn').onclick = async function () {
    if (!currentMatch) return;
    var body = new FormData();
    body.append('score_me', document.getElementById('scoreMe').value || '0');
    body.append('score_opp', document.getElementById('scoreOpp').value || '0');
    var file = document.getElementById('shot').files[0];
    if (file) body.append('screenshot', file);
    var res = await fetch('/api/match/' + currentMatch.id + '/result', { method: 'POST', body: body });
    if (res.ok) {
        playSound('result');
        say('Result posted. Opponent has 2 minutes to agree or dispute.');
        checkQueue();
    } else {
        say('Could not post the result');
    }
};

document.getElementById('agreeBtn').onclick = async function () {
    if (!currentMatch) return;
    var res = await fetch('/api/match/' + currentMatch.id + '/agree', { method: 'POST' });
    if (res.ok) {
        playSound('result');
        say('Score agreed. Ratings updated.');
        loadUser();
        loadHistory();
        loadLeaderboard();
        checkQueue();
    }
};

document.getElementById('disputeBtn').onclick = async function () {
    if (!currentMatch) return;
    var res = await fetch('/api/match/' + currentMatch.id + '/dispute', { method: 'POST' });
    if (res.ok) {
        say('Disputed. Admin will set the score. Ratings stay on hold.');
        checkQueue();
    }
};

document.getElementById('forfeitBtn').onclick = async function () {
    if (!currentMatch) return;
    if (!confirm('Give the opponent the win?')) return;
    var res = await fetch('/api/match/' + currentMatch.id + '/forfeit', { method: 'POST' });
    if (res.ok) {
        playSound('result');
        say('Opponent awarded the win.');
        loadUser();
        loadHistory();
        checkQueue();
    }
};

document.getElementById('saveProfileBtn').onclick = async function () {
    var data = await saveSocial(false);
    if (!data || !data.success) return;
    say('Socials saved. Other players can see them.');
    loadUser();
    loadLeaderboard();
};

document.getElementById('saveSquadBtn').onclick = async function () {
    var file = document.getElementById('squadFile').files[0];
    if (!file) {
        say('Choose a squad screenshot first');
        return;
    }
    var body = new FormData();
    body.append('squad', file);
    var res = await fetch('/api/squad', { method: 'POST', body: body });
    if (res.ok) {
        say('Squad uploaded');
        loadUser();
    } else {
        say('Upload a png or jpg');
    }
};

async function updateCountdown() {
    var res = await fetch('/api/league/countdown');
    var data = await res.json();
    var node = document.getElementById('countdown');
    node.textContent = (data.phase || 'Phase 1') + ' · ' + (data.label || '');
}

loadUser();
loadHistory();
loadLeaderboard();
checkQueue();
updateCountdown();
pollTimer = setInterval(checkQueue, 2000);
setInterval(updateCountdown, 15000);
setInterval(rotateTip, 8000);
setInterval(function () {
    if (!currentMatch || currentMatch.status !== 'pending') return;
    var node = document.getElementById('proceedTimer');
    if (!node) return;
    var left = parseInt(node.textContent, 10);
    if (left > 0) node.textContent = String(left - 1);
}, 1000);