// Las respuestas se califican exclusivamente en el servidor al finalizar.
(function () {
  const stage = document.getElementById("quizStage");
  if (!stage) return;
  const mode = stage.dataset.mode || "quiz";
  const blocks = Array.from(stage.querySelectorAll(".q-block"));
  const bar = document.getElementById("quizBar");
  const total = blocks.length;
  const answers = JSON.parse(document.getElementById("attempt-answers").textContent);
  const savedResult = JSON.parse(document.getElementById("attempt-result").textContent);
  const recovered = new Set(Object.keys(answers));
  const attemptUrl = new URL(window.location.href);
  attemptUrl.searchParams.set("attempt", stage.dataset.attempt);
  window.history.replaceState(null, "", attemptUrl);
  let idx = 0;
  let submitting = false;
  const error = document.createElement("p");
  error.className = "quiz-goal";
  error.setAttribute("role", "alert");
  error.hidden = true;
  stage.after(error);

  const heartsBox = document.getElementById("quizHearts");
  if (heartsBox) {
    heartsBox.textContent = "Vidas: " + heartsBox.dataset.hearts + "/" + heartsBox.dataset.max;
  }

  function csrf() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
  }
  function escapeHtml(value) {
    const span = document.createElement("span");
    span.textContent = String(value || "");
    return span.innerHTML.replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  blocks.forEach(function (block) {
    const wrap = block.querySelector(".q-options");
    if (wrap) {
      const options = Array.from(wrap.children);
      for (let i = options.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [options[i], options[j]] = [options[j], options[i]];
      }
      options.forEach(function (option) {
        option.setAttribute("aria-pressed", "false");
        wrap.appendChild(option);
      });
    }
  });
  function setBar() {
    if (bar && total) bar.style.width = (idx / total) * 100 + "%";
  }
  idx = blocks.findIndex(function (block) { return !recovered.has(block.dataset.qid); });
  if (idx < 0) idx = Math.max(0, total - 1);
  blocks.forEach(function (block, index) {
    block.hidden = index !== idx;
    if (!recovered.has(block.dataset.qid)) return;
    block.classList.add("answered");
    block.querySelector(".q-next").disabled = false;
    block.querySelectorAll(".q-opt").forEach(function (option) {
      const chosen = String(answers[block.dataset.qid]) === option.dataset.oid;
      option.classList.toggle("selected", chosen);
      option.setAttribute("aria-pressed", String(chosen));
      option.disabled = true;
    });
    const input = block.querySelector(".q-text-input");
    if (input) { input.value = answers[block.dataset.qid]; input.disabled = true; }
    const check = block.querySelector(".q-check");
    if (check) check.disabled = true;
  });
  setBar();
  if (Object.keys(savedResult).length) {
    renderResult(savedResult);
    renderFeedback(savedResult.feedback || []);
  }

  function select(block, value) {
    if (submitting || block !== blocks[idx] || recovered.has(block.dataset.qid)) return;
    answers[block.dataset.qid] = value;
    block.classList.add("answered");
    block.querySelector(".q-next").disabled = false;
  }
  function onCheckText(block) {
    const input = block.querySelector(".q-text-input");
    if (!input || !input.value.trim()) return;
    select(block, input.value.trim());
  }
  stage.addEventListener("click", function (event) {
    const option = event.target.closest(".q-opt");
    if (option) {
      const block = option.closest(".q-block");
      if (submitting || block !== blocks[idx] || recovered.has(block.dataset.qid)) return;
      select(block, option.dataset.oid);
      block.querySelectorAll(".q-opt").forEach(function (item) {
        item.classList.toggle("selected", item === option);
        item.setAttribute("aria-pressed", String(item === option));
      });
      return;
    }
    const check = event.target.closest(".q-check");
    if (check) return onCheckText(check.closest(".q-block"));
    if (event.target.closest(".q-next")) onNext();
  });
  stage.addEventListener("input", function (event) {
    if (!event.target.matches(".q-text-input") || submitting) return;
    const block = event.target.closest(".q-block");
    delete answers[block.dataset.qid];
    block.classList.remove("answered");
    block.querySelector(".q-next").disabled = true;
  });
  stage.addEventListener("keydown", function (event) {
    if (event.key === "Enter" && event.target.matches(".q-text-input")) {
      event.preventDefault();
      onCheckText(event.target.closest(".q-block"));
    }
  });
  async function onNext() {
    if (submitting || !blocks[idx].classList.contains("answered")) return;
    if (idx === total - 1) return finish();
    submitting = true;
    error.hidden = true;
    stage.setAttribute("aria-busy", "true");
    const controls = Array.from(blocks[idx].querySelectorAll("button, input"));
    const disabled = controls.map(function (control) { return control.disabled; });
    controls.forEach(function (control) { control.disabled = true; });
    try {
      const response = await fetch(stage.dataset.draft, {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" },
        body: JSON.stringify({ answers: answers }),
      });
      const data = await response.json();
      if (!response.ok || data.error) throw new Error(data.error || "No pudimos guardar la respuesta.");
      if (data.complete) {
        renderResult(data.result);
        renderFeedback(data.result.feedback || []);
        return;
      }
      recovered.add(blocks[idx].dataset.qid);
      blocks[idx].hidden = true;
      idx++;
      blocks[idx].hidden = false;
      const heading = blocks[idx].querySelector(".q-text");
      heading.setAttribute("tabindex", "-1");
      heading.focus();
      setBar();
    } catch (failure) {
      error.textContent = failure instanceof TypeError || failure instanceof SyntaxError
        ? "No pudimos confirmar el guardado. Revisa tu conexión y pulsa Continuar otra vez."
        : failure.message;
      error.hidden = false;
    } finally {
      submitting = false;
      controls.forEach(function (control, index) { control.disabled = disabled[index]; });
      stage.removeAttribute("aria-busy");
    }
  }
  async function finish() {
    if (submitting) return;
    submitting = true;
    error.hidden = true;
    const controls = Array.from(blocks[idx].querySelectorAll("button, input"));
    const disabled = controls.map(function (control) { return control.disabled; });
    controls.forEach(function (control) { control.disabled = true; });
    stage.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(stage.dataset.finish, {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "Content-Type": "application/json" },
        body: JSON.stringify({ answers: answers, attempt_id: stage.dataset.attempt }),
      });
      let data;
      try { data = await response.json(); } catch (_) { data = null; }
      if (!response.ok || !data || data.error) {
        const fallback = response.redirected || response.status === 401
          ? "Tu sesión terminó. Vuelve a entrar para continuar."
          : "No pudimos guardar el resultado. Conservamos tus respuestas en esta pantalla.";
        throw new Error(data && data.error ? data.error : fallback);
      }
      renderResult(data);
      if (window.AstroAudio) window.AstroAudio.play("complete");
      renderFeedback(data.feedback || []);
    } catch (failure) {
      error.textContent = failure instanceof TypeError
        ? "Se perdió la conexión. No pudimos confirmar si se guardó el resultado."
        : failure.message;
      error.hidden = false;
    } finally {
      submitting = false;
      controls.forEach(function (control, index) { control.disabled = disabled[index]; });
      stage.removeAttribute("aria-busy");
    }
  }
  function renderFeedback(feedback) {
    const box = document.getElementById("quizResult");
    if (!feedback.length) return;
    const heading = document.createElement("h2");
    heading.textContent = "Revisa tus respuestas";
    box.appendChild(heading);
    feedback.forEach(function (item) {
      const card = document.createElement("section");
      card.className = "q-explain";
      const content = document.createElement("div");
      const title = document.createElement("h3");
      title.textContent = (item.correct ? "Correcta: " : "Por repasar: ") + item.question;
      const solution = document.createElement("p");
      solution.textContent = "Respuesta: " + item.solution;
      const explanation = document.createElement("p");
      explanation.textContent = item.explanation;
      content.append(title, solution, explanation);
      card.appendChild(content);
      box.appendChild(card);
    });
    const title = box.querySelector("h2");
    title.setAttribute("tabindex", "-1");
    title.focus();
  }

  function confetti() {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var canvas = document.createElement("canvas");
    canvas.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:9999";
    canvas.width = window.innerWidth;
    canvas.height = window.innerHeight;
    document.body.appendChild(canvas);
    var ctx = canvas.getContext("2d");
    var colors = ["#4f7cff", "#8b5cff", "#b18bff", "#ffce4d", "#ff6b81", "#3ddc84"];
    var parts = [];
    for (var i = 0; i < 90; i++) {
      parts.push({
        x: Math.random() * canvas.width,
        y: -20 - Math.random() * canvas.height * 0.4,
        w: 6 + Math.random() * 6,
        h: 8 + Math.random() * 8,
        c: colors[i % colors.length],
        vy: 2 + Math.random() * 3.5,
        vx: -1.5 + Math.random() * 3,
        rot: Math.random() * 6,
        vr: -0.2 + Math.random() * 0.4,
      });
    }
    var start = Date.now();
    (function frame() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      parts.forEach(function (p) {
        p.x += p.vx;
        p.y += p.vy;
        p.rot += p.vr;
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.rot);
        ctx.fillStyle = p.c;
        ctx.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
        ctx.restore();
      });
      if (Date.now() - start < 2600) requestAnimationFrame(frame);
      else canvas.remove();
    })();
  }

  function badge(cls, icon) {
    return (
      '<div class="res-badge ' +
      cls +
      '"><svg class="ico" width="44" height="44" viewBox="0 0 64 64"><use href="#i-' +
      icon +
      '"></use></svg></div>'
    );
  }
  function plural(n) {
    return n === 1 ? "" : "s";
  }

  // ---- Pantallas de resultado por modo ----
  function achievementsHtml(list) {
    if (!list || !list.length) return "";
    let out = '<div class="res-achs">';
    list.forEach(function (a) {
      out +=
        '<div class="res-ach"><svg class="ico" width="26" height="26" viewBox="0 0 64 64"><use href="#i-' +
        escapeHtml(a.icon || "star") +
        '"></use></svg><span>Logro: <b>' +
        escapeHtml(a.name) +
        "</b></span></div>";
    });
    return out + "</div>";
  }

  function resultQuiz(data) {
    const ruta = stage.dataset.ruta;
    const passed = data.passed;
    let rewards = "";
    if (data.xp_earned > 0) {
      rewards =
        '<div class="res-rewards"><span class="res-xp">+' +
        data.xp_earned +
        " XP" +
        (data.doubled ? " x2" : "") +
        "</span>";
      if (data.coins_earned > 0)
        rewards += '<span class="res-coins">+' + data.coins_earned + " Cosmos</span>";
      rewards += "</div>";
    } else if (passed) {
      rewards = '<div class="res-xp muted">Ya habías ganado las recompensas de esta lección</div>';
    }
    if (data.daily_bonus > 0) {
      rewards +=
        '<div class="res-daily"><svg class="ico inline" width="18" height="18" viewBox="0 0 64 64" aria-hidden="true"><use href="#i-target"></use></svg> ¡Meta diaria cumplida! +' +
        data.daily_bonus +
        " Cosmos</div>";
    }
    if (data.hearts_lost > 0) {
      rewards +=
        '<div class="res-hearts">Perdiste ' +
        data.hearts_lost +
        " vida" +
        plural(data.hearts_lost) +
        " · te quedan " +
        data.hearts +
        "/" +
        data.hearts_max +
        "</div>";
    }
    if (passed) {
      try {
        confetti();
      } catch (e) {}
    }
    if (data.signup_url) {
      return (
        '<div class="result-card ' +
        (passed ? "ok" : "fail") +
        '">' +
        badge(passed ? (data.perfect ? "perfect" : "ok") : "fail", passed ? "check" : "x") +
        "<h2>" +
        (passed ? "Lección lista" : "Casi lo tienes") +
        "</h2>" +
        '<p class="res-score">Acertaste <b>' +
        data.correct +
        "</b> de <b>" +
        data.total +
        "</b></p>" +
        "<p class=\"res-score\">Crea tu cuenta para guardar esta lección.</p>" +
        '<div class="res-actions">' +
        (passed ? "" : '<a href="" onclick="location.href=location.pathname;return false;" class="btn">Reintentar</a>') +
        '<a href="' +
        data.signup_url +
        '" class="btn btn-primary">Crear cuenta y guardar</a>' +
        "</div></div>"
      );
    }
    const badgeClass = passed ? (data.perfect ? "perfect" : "ok") : "fail";
    return (
      '<div class="result-card ' +
      (passed ? "ok" : "fail") +
      '">' +
      badge(badgeClass, passed ? "check" : "x") +
      "<h2>" +
      (passed ? (data.perfect ? "¡Perfecto!" : "¡Lección completada!") : "Casi lo tienes") +
      "</h2>" +
      '<p class="res-score">Acertaste <b>' +
      data.correct +
      "</b> de <b>" +
      data.total +
      "</b></p>" +
      (!passed && data.needed
        ? '<p class="res-needed">Necesitabas <b>' + data.needed + "</b> para aprobar este nivel</p>"
        : "") +
      rewards +
      '<div class="res-stats"><span>Racha: <b>' +
      data.streak +
      "</b> día" +
      plural(data.streak) +
      "</span>" +
      "<span>Total: <b>" +
      data.total_xp +
      " XP</b></span>" +
      "<span><b>" +
      data.total_coins +
      "</b> Cosmos</span></div>" +
      achievementsHtml(data.newly_achievements) +
      '<div class="res-actions">' +
      (passed ? "" : '<a href="" onclick="location.href=location.pathname;return false;" class="btn">Reintentar</a>') +
      '<a href="' +
      ruta +
      '" class="btn btn-primary">Volver a la ruta →</a>' +
      "</div></div>"
    );
  }

  function resultReview(data) {
    const ruta = stage.dataset.ruta;
    const perfect = data.correct === data.total && data.total > 0;
    if (perfect) {
      try {
        confetti();
      } catch (e) {}
    }
    let rewards = "";
    if (data.xp_earned > 0) {
      rewards = '<div class="res-rewards"><span class="res-xp">+' + data.xp_earned + " XP</span></div>";
    }
    return (
      '<div class="result-card ok">' +
      badge(perfect ? "perfect" : "ok", "progress") +
      "<h2>" +
      (perfect ? "¡Repaso perfecto!" : "¡Repaso hecho!") +
      "</h2>" +
      '<p class="res-score">Recordaste <b>' +
      data.correct +
      "</b> de <b>" +
      data.total +
      "</b></p>" +
      rewards +
      '<div class="res-stats"><span>Racha: <b>' +
      data.streak +
      "</b> día" +
      plural(data.streak) +
      "</span>" +
      "<span>Total: <b>" +
      data.total_xp +
      " XP</b></span></div>" +
      '<p class="res-srs">La primera práctica del día programa el próximo repaso. Cada pregunta da XP una vez al día.</p>' +
      '<div class="res-actions">' +
      '<a href="' +
      window.location.pathname +
      '" class="btn">Repasar más</a>' +
      '<a href="' +
      ruta +
      '" class="btn btn-primary">Volver a la ruta →</a>' +
      "</div></div>"
    );
  }

  function resultExam(data) {
    const cert = stage.dataset.cert;
    const passed = data.passed;
    if (passed) {
      try {
        confetti();
      } catch (e) {}
    }
    let rewards = "";
    if (data.bonus > 0)
      rewards = '<div class="res-rewards"><span class="res-coins">+' + data.bonus + " Cosmos</span></div>";
    const title = passed
      ? data.honors
        ? "¡Aprobado con honores!"
        : "¡Examen superado!"
      : "No alcanzaste el 80%";
    return (
      '<div class="result-card ' +
      (passed ? "ok" : "fail") +
      '">' +
      badge(passed ? (data.honors ? "perfect" : "ok") : "fail", passed ? "trophy" : "x") +
      "<h2>" +
      title +
      "</h2>" +
      '<p class="res-score">Nota: <b>' +
      data.pct +
      "%</b> · " +
      data.correct +
      "/" +
      data.total +
      "</p>" +
      rewards +
      '<div class="res-stats"><span>Mejor nota: <b>' +
      data.best_score +
      "%</b></span></div>" +
      '<div class="res-actions">' +
      (passed ? "" : '<a href="" onclick="location.href=location.pathname;return false;" class="btn">Reintentar</a>') +
      '<a href="' +
      cert +
      '" class="btn btn-primary">Ver certificado →</a>' +
      "</div></div>"
    );
  }

  function resultDuel(data) {
    const back = stage.dataset.duels;
    let title, cls, icon, sub;
    if (!data.both_done) {
      title = "Reto enviado";
      cls = "ok";
      icon = "flame";
      sub = "Acertaste <b>" + data.my_score + "/" + data.total + "</b>. Esperando a tu rival...";
    } else if (data.outcome === "win") {
      title = "Ganaste!";
      cls = "perfect";
      icon = "trophy";
      try {
        confetti();
      } catch (e) {}
      sub = "Tu <b>" + data.my_score + "</b> · rival <b>" + data.rival_score + "</b>";
    } else if (data.outcome === "lose") {
      title = "Perdiste";
      cls = "fail";
      icon = "x";
      sub = "Tu <b>" + data.my_score + "</b> · rival <b>" + data.rival_score + "</b>";
    } else {
      title = "Empate";
      cls = "ok";
      icon = "flame";
      sub = "Ambos <b>" + data.my_score + "/" + data.total + "</b>";
    }
    return (
      '<div class="result-card">' +
      badge(cls, icon) +
      "<h2>" +
      title +
      '</h2><p class="res-score">' +
      sub +
      "</p>" +
      '<div class="res-actions"><a href="' +
      back +
      '" class="btn btn-primary">Ver mis duelos →</a></div></div>'
    );
  }

  function errorCard() {
    const back = stage.dataset.ruta || stage.dataset.cert || stage.dataset.duels || "/app/";
    return (
      '<div class="result-card"><h2>Ups</h2><p>No pudimos guardar tu resultado. Revisa tu conexión.</p>' +
      '<a href="' +
      back +
      '" class="btn btn-primary">Volver</a></div>'
    );
  }

  function renderResult(data) {
    stage.hidden = true;
    bar.style.width = "100%";
    const box = document.getElementById("quizResult");
    if (!data) {
      box.innerHTML = errorCard();
      box.hidden = false;
      return;
    }
    let html;
    if (mode === "review") html = resultReview(data);
    else if (mode === "exam") html = resultExam(data);
    else if (mode === "duel") html = resultDuel(data);
    else html = resultQuiz(data);
    box.innerHTML = html;
    box.hidden = false;
  }
})();
