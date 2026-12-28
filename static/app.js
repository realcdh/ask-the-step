"use strict";
// Answers live on this device only. A shared link carries them after "#", which is never sent to a server.
(() => {
  const root = document.body.dataset.root;
  const KEY = "ask-the-step";
  const VALUES = ["", "y", "n", "u"];
  const MAX = 12, NAME = 30, LINK = 4096;
  const UP = "출입문 기록이 있거나 전화로 확인한 곳", DOWN = "전화로 물어볼 곳", HARD = "들어가기 어려운 곳";
  const BLANK = { a: "", r: "", b: "", c: "", d: "" };
  let memory = [], blocked = false, places = {};

  try { localStorage.setItem(KEY + "-t", "1"); localStorage.removeItem(KEY + "-t"); } catch { blocked = true; }
  const load = () => {
    if (blocked) return memory;
    try {
      const v = JSON.parse(localStorage.getItem(KEY) || "[]");
      return Array.isArray(v) ? v : [];
    } catch { return []; }
  };
  const save = (items) => {
    memory = items;
    if (!blocked) try { localStorage.setItem(KEY, JSON.stringify(items)); } catch { blocked = true; warn(); }
  };
  const keyOf = (i) => i.id || "=" + i.name;
  const find = (k) => load().find((i) => keyOf(i) === k);
  const put = (item) => {
    const items = load();
    const n = items.findIndex((i) => keyOf(i) === keyOf(item));
    if (n >= 0) items[n] = item;
    else if (items.length >= MAX) return false;
    else items.push(item);
    save(items);
    return true;
  };
  const drop = (k) => save(load().filter((i) => keyOf(i) !== k));

  function el(tag, attrs, ...kids) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    node.append(...kids.filter((x) => x !== null && x !== false && x !== ""));
    return node;
  }
  const banner = (text, cls) => {
    if (!document.querySelector("." + cls))
      document.querySelector("main").prepend(el("p", { class: "banner " + cls }, text));
  };
  const warn = () => banner("이 브라우저에는 저장되지 않습니다. 링크를 보내 두세요", "blocked");

  // A name typed by the visitor is looked up in the public records of the chosen region: id "r:<sido>:<name>".
  const TYPED = /^r:([가-힣]{2}):([0-9a-z가-힣]{1,30})$/;
  const norm = (s) => s.normalize("NFC").replace(/\([^)]*\)/g, "").toLowerCase().replace(/[^0-9a-z가-힣]/g, "");
  const files = {};
  const records = (sido) => files[sido] ||= fetch(root + "records/" + encodeURIComponent(sido) + ".json")
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .catch((err) => { delete files[sido]; throw err; });
  // a record answers to several names (해변, 해수욕장): its shortest name is the one id, so it is one line in the trip
  const recordId = (file, sido, form) => `r:${sido}:` + Object.keys(file.names)
    .filter((k) => file.names[k] === file.names[form]).reduce((a, b) => (b.length < a.length ? b : a));
  async function typed(id) {
    const m = TYPED.exec(id);
    if (!m) return false;
    const file = await records(m[1]);
    if (!Object.hasOwn(file.names, m[2])) return false;
    const [name, sentence, up, number, date, address, alt] = file.places[file.names[m[2]]];
    places[id] = { typed: true, name, sentence, above: Boolean(up), phone: number, date, address, sido: m[1],
      alt: alt.map(([row, km]) => {
        const [n, tel, day, ai] = file.near[row];
        return { name: n, phone: tel, date: day, km, ai, id: recordId(file, m[1], norm(n)) };
      }) };
    return true;
  }

  const nameOf = (i) => (i.id && places[i.id] ? places[i.id].name : i.name);
  const outcome = (i) =>
    i.a === "n" || (i.a === "y" && i.r === "y") ? "up"
      : i.a === "y" && i.r === "n" ? "no"
        : i.a === "u" || (i.a === "y" && i.r === "u") ? "again" : "";
  const above = (i) => {
    const o = outcome(i);
    return o === "up" ? true : o === "no" ? false : Boolean(places[i.id] && places[i.id].above);
  };
  const day = (d) => `${Number(d.slice(5, 7))}월 ${Number(d.slice(8))}일`;
  const today = () => {
    const t = new Date();
    return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
  };
  function said(i) {
    const out = [];
    const o = outcome(i);
    if (o === "up") out.push(`${day(i.d)} 전화로 확인: ${i.a === "n" ? "턱 없음" : "턱이 있지만 경사로 있음"}`);
    if (o === "no") out.push("입구에 턱이 있고 경사로가 없다고 들음");
    if (o === "again") out.push("다시 물어볼 곳");
    if (i.b === "y") out.push("휠체어 화장실은 있다고 들음");
    if (i.b === "n") out.push("휠체어 화장실은 없다고 들음");
    if (i.c === "y") out.push("주차칸에서 입구까지 턱 없이 갈 수 있다고 들음");
    if (i.c === "n") out.push("주차칸에서 입구까지 턱 없이 갈 수 없다고 들음");
    if (i.d && Date.now() - new Date(i.d + "T00:00:00").getTime() > 30 * 864e5) out.push("전화한 지 30일이 지났습니다");
    return out;
  }

  function phone(number, date) {
    const tel = String(number || "").replace(/[^0-9-]/g, "");
    return [el("a", { class: "call", href: "tel:" + tel }, "전화 " + tel), date ? el("small", {}, date + " 기록") : null];
  }
  function phoneFor(item) {
    const p = places[item.id];
    if (p && p.phone) return phone(p.phone, p.date);
    return [el("a", { class: "call", href: "tel:1330" }, "전화 관광안내 1330"), " ",
      el("a", { href: "https://map.kakao.com/link/search/" + encodeURIComponent(nameOf(item)), rel: "noopener",
        target: "_blank" }, "지도에서 번호 찾기")];
  }

  // a place this person was told has a step and no ramp is not offered again
  function options(item) {
    const p = places[item.id];
    const no = load().filter((i) => outcome(i) === "no");
    return ((p && p.alt) || []).filter((a) => !no.some((i) => i.id === a.id || norm(nameOf(i)) === norm(a.name)));
  }

  function alternatives(item) {
    const p = places[item.id];
    const list = options(item);
    const all = Object.values(places).filter((x) => !x.typed);
    const sido = all.some((x) => x.sido === (p ? p.sido : item.sido)) ? (p ? p.sido : item.sido) : "";
    if (!list.length && !all.length) return "";
    if (!list.length)
      return el("p", {}, el("a", { href: root + (sido ? "area/" + encodeURIComponent(sido) + "/" : "") },
        sido ? sido + "에서 출입문 기록이 있는 곳 보기" : "다른 지역 보기"));
    return el("div", { class: "alt" }, el("h3", {}, "바꿔 갈 곳"),
      el("ul", {}, ...list.map((a) => el("li", {}, el("b", {}, a.name),
        el("small", {}, [a.km === null ? (p.gu ? "같은 " + p.gu : "") : a.km < 0.1 ? "직선거리 0.1 km 미만" : `직선거리 ${a.km} km`, a.ai === false ? "AI가 권한 곳은 아닙니다" : ""]
          .filter(Boolean).join(" · ")), ...(a.phone ? phone(a.phone, a.date) : [el("small", {}, a.date + " 기록")])))),
      el("small", {}, "출입문, 화장실, 주차장 기록이 모두 있는 곳입니다. 가기 전에 전화로 확인하세요. 직선거리는 이 서비스가 계산했습니다"));
  }

  // the three questions; answer buttons sit under each question
  function panel(base, onchange) {
    const box = el("div", { class: "panel" });
    let note = "";
    const draw = () => {
      const item = find(keyOf(base)) || { ...BLANK, ...base };
      const focus = box.contains(document.activeElement) && document.activeElement.dataset.q;
      const question = (field, text, yes = "있음", no = "없음") => el("fieldset", {}, el("legend", {}, text),
        el("div", { class: "answers" }, ...[["y", yes], ["n", no], ["u", "모름"]].map(([v, t]) =>
          el("button", { type: "button", "data-q": field + v, "aria-pressed": String(item[field] === v),
            onclick: () => {
              const next = { ...item, [field]: v, d: today() };
              if (next.a !== "y") next.r = "";
              note = put(next) ? "" : `내 여행에는 ${MAX}곳까지 넣을 수 있습니다`;
              draw();
              if (onchange) onchange();
            } }, t))));
      box.replaceChildren(el("h2", {}, "전화로 물을 것"), ...phoneFor(item),
        question("a", "입구에 턱이나 계단이 있나요?"),
        item.a === "y" ? question("r", "경사로가 있나요?") : "",
        question("b", "휠체어가 들어가는 화장실이 있나요?"),
        question("c", "장애인 주차칸에서 입구까지 턱 없이 갈 수 있나요?", "갈 수 있음", "갈 수 없음"),
        find(keyOf(item)) ? "" : el("button", { type: "button", class: "later", onclick: () => {
          note = put(item) ? "내 여행에 넣었습니다" : `내 여행에는 ${MAX}곳까지 넣을 수 있습니다`;
          draw();
        } }, "나중에 전화하려고 내 여행에 넣기"),
        el("div", { role: "status" }, note, ...said(item).map((s) => el("p", { class: "result" }, s))),
        outcome(item) === "no" ? alternatives(item) : "");
      if (focus) box.querySelector(`[data-q="${focus}"]`)?.focus();
    };
    draw();
    return box;
  }

  // lists: stored answers move a line across the threshold
  function lists() {
    document.querySelectorAll(".split").forEach((split) => {
      split.querySelectorAll("li[data-id]").forEach((li) => {
        const item = find(li.dataset.id);
        const add = li.querySelector(".add");
        if (add) {
          add.hidden = false;
          add.textContent = item ? "내 여행에 넣었음" : "내 여행에 넣기";
          add.onclick = () => {
            const ok = find(li.dataset.id) || put({ ...BLANK, id: li.dataset.id, name: li.dataset.name, sido: "" });
            add.textContent = ok ? "내 여행에 넣었음" : `${MAX}곳까지 넣을 수 있습니다`;
          };
        }
        li.querySelector(".swap")?.remove();
        const o = item && item.d ? outcome(item) : "";
        const hard = o === "no";
        if (add) add.hidden = hard;
        const ask = li.querySelector(".ask");
        if (ask) ask.hidden = hard;
        const state = li.querySelector(".state");
        state.querySelector(".heard")?.remove();
        if (!(item && item.d) && !li.parentElement.classList.contains("hard")) return;
        if (item && item.d) state.append(el("small", { class: "heard" }, said(item).join(" · ")));
        if (hard) li.append(el("a", { class: "ask swap", href: li.querySelector(".place").getAttribute("href") + "#ask" },
          "바꿔 갈 곳 보기"));
        const up = o === "up" || li.dataset.above === "1";
        const target = split.querySelector(hard ? ".hard" : up ? ".above" : ".below");
        if (li.parentElement !== target) {
          target.append(li);
          li.classList.add("moved");
        }
      });
      split.querySelectorAll("details.more").forEach((more) => {
        const n = more.querySelector("ul").children.length;
        more.querySelector("summary").textContent = `나머지 ${n}곳 보기`;
        more.hidden = !n;
      });
      split.querySelector(".hard-box").hidden = !split.querySelector(".hard").children.length;
    });
  }

  const encode = (items) => {
    const rows = items.map((i) => [i.id, i.a, i.r, i.b, i.c, i.d, nameOf(i).slice(0, NAME)]); // decode() refuses longer names
    const bytes = new TextEncoder().encode(JSON.stringify(rows));
    return btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  };
  function unpack(text) {
    if (text.length > LINK) return null;
    try {
      const raw = atob(text.replace(/-/g, "+").replace(/_/g, "/"));
      return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(raw, (c) => c.charCodeAt(0))));
    } catch { return null; }
  }
  function decode(text) {
    try {
      const rows = unpack(text);
      if (!Array.isArray(rows) || rows.length > MAX) return null;
      const items = [];
      for (const row of rows) {
        if (!Array.isArray(row) || row.length !== 7 || !row.every((x) => typeof x === "string")) return null;
        const [id, a, r, b, c, d, name] = row;
        if (![a, r, b, c].every((v) => VALUES.includes(v)) || !/^(\d{4}-\d\d-\d\d)?$/.test(d) || name.length > NAME)
          return null;
        if (d ? new Date(d).toISOString().slice(0, 10) !== d : a || r || b || c) return null; // an answer needs a real day
        const known = Object.hasOwn(places, id);
        if (!known && !name.trim()) continue;
        // a place that has left the list since the link was made stays in it under its name
        items.push({ id: known || unread.has(id) ? id : "", a, r, b, c, d, name: known ? places[id].name.slice(0, NAME) : name, sido: "" });
      }
      return items;
    } catch { return null; }
  }

  function message(items) {
    const heard = (i) => [`${day(i.d)} 전화`,
      i.a === "n" ? "턱 없음" : i.r === "y" ? "턱이 있지만 경사로 있음" : "턱 있고 경사로 없음",
      { y: "휠체어 화장실 있음", n: "휠체어 화장실 없음" }[i.b],
      { y: "주차칸에서 턱 없이 갈 수 있음", n: "주차칸에서 턱 없이 갈 수 없음" }[i.c]].filter(Boolean).join(", ");
    const note = (i) => !i.d ? "아직 전화 안 함" : ["up", "no"].includes(outcome(i)) ? heard(i) : "다시 물어볼 곳";
    const swap = (i) => {
      const names = options(i).map((a) => a.name);
      return names.length ? ", 바꿔 갈 곳: " + names.join(", ") : "";
    };
    const part = (title, list, more = () => "") =>
      list.length ? `${title}: ` + list.map((i) => `${nameOf(i)}(${note(i)}${more(i)})`).join(", ") : "";
    return [part(UP, items.filter(above)),
      part(DOWN, items.filter((i) => !above(i) && outcome(i) !== "no")),
      part(HARD, items.filter((i) => outcome(i) === "no"), swap)].filter(Boolean).join("\n");
  }
  async function send(status) {
    const items = load();
    const url = new URL(root + "trip/#t=" + encode(items), location.href).href;
    const text = message(items);
    try {
      if (navigator.share) await navigator.share({ text, url });
      else {
        await navigator.clipboard.writeText(text + "\n" + url);
        status.textContent = "복사했습니다";
      }
    } catch (err) {
      if (err.name !== "AbortError") status.replaceChildren(el("textarea", { rows: "4", readonly: "" }, text + "\n" + url));
    }
  }

  function trip() {
    const box = document.getElementById("trip");
    if (!box) return;
    const empty = document.getElementById("empty");
    const direct = document.querySelector(".direct");
    const received = location.hash.startsWith("#t=") ? decode(location.hash.slice(3)) : undefined;
    const open = new Set();
    // the pressed button and where it was on screen, noted before any redraw, so the redraw leaves it there
    let at;
    box.addEventListener("click", (ev) => {
      const b = ev.target.closest("li button");
      at = b && { key: b.closest("li").dataset.key, sel: b.dataset.q ? `[data-q="${b.dataset.q}"]` : "[aria-expanded]",
        top: b.getBoundingClientRect().top };
    }, true);
    const keep = (y) => {
      const b = at && box.querySelector(`li[data-key="${CSS.escape(at.key)}"] ${at.sel}`);
      window.scrollTo({ top: b ? window.scrollY + b.getBoundingClientRect().top - at.top : y, behavior: "instant" });
      at = null;
    };

    const draw = () => {
      const items = received || load();
      empty.hidden = items.length > 0 || received !== undefined;
      direct.hidden = received !== undefined;
      if (received === null) {
        box.replaceChildren(el("p", { class: "banner" }, "받은 링크를 읽지 못했습니다"),
          el("a", { href: root + "trip/" }, "내 여행 보기"));
        return;
      }
      const row = (i, hard) => {
        const k = keyOf(i);
        const p = places[i.id];
        const name = p && p.slug ? el("a", { href: root + "place/" + encodeURIComponent(p.slug) + "/" }, p.name) : nameOf(i);
        const kids = [el("h3", {}, name), el("small", {}, p ? p.sentence : unread.has(i.id) ? "공공 기록을 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요"
            : i.id ? "지금 목록에 없는 곳입니다" : "직접 적은 곳입니다. 공공 기록에서 같은 이름을 찾지 못했습니다"),
          p && p.address ? el("small", {}, "기록에 적힌 주소: " + p.address) : "",
          ...said(i).map((s) => el("p", { class: "result" }, s))];
        if (!received) {
          kids.push(el("div", { class: "row" }, ...phoneFor(i),
            el("button", { type: "button", "aria-expanded": String(open.has(k)), onclick: () => {
              open.has(k) ? open.delete(k) : open.add(k);
              draw();
            } }, i.d ? "답 고치기" : "답 적기"),
            el("button", { type: "button", onclick: () => { drop(k); open.delete(k); draw(); } }, "빼기")));
          if (open.has(k)) kids.push(panel(i, draw));
        }
        if (hard && !open.has(k)) kids.push(alternatives(i));
        return el("li", { "data-key": k }, ...kids);
      };
      const part = (title, cls, list) => [el("h2", {}, title),
        cls === "up" && list.length ? el("p", {}, box.dataset.door) : "", el("ul", { class: "trip " + cls }, ...list.map((i) => row(i, cls === "hard")))];
      const status = el("div", { role: "status" });
      const y = window.scrollY;
      box.replaceChildren();
      if (!items.length) {
        if (received) box.append(el("p", {}, "받은 여행표가 비어 있습니다"));
        return;
      }
      const hard = items.filter((i) => outcome(i) === "no");
      box.append(
        ...(received ? [el("h2", {}, "받은 여행표")] : []),
        ...part(UP, "up", items.filter(above)),
        el("div", { class: "step", role: "separator", "aria-label": "문턱" }),
        ...part(DOWN, "down", items.filter((i) => !above(i) && outcome(i) !== "no")),
        ...(hard.length ? part(HARD, "hard", hard) : []),
        received
          ? el("button", { type: "button", class: "send", onclick: () => {
            // the later call wins; an answer already on this device is kept when it is as new
            const full = items.filter((i) => !((find(keyOf(i)) || { d: "-" }).d >= i.d) && !put(i)).length;
            if (blocked) warn();
            if (full) status.textContent = `${MAX}곳까지만 저장했습니다`;
            else location.href = root + "trip/";
          } }, "내 기기에 저장")
          : el("button", { type: "button", class: "send", onclick: () => send(status) }, "가족에게 보내기"),
        status);
      keep(y);
    };
    draw();
    document.addEventListener("trip", draw);
    window.addEventListener("hashchange", () => location.reload());
  }

  function directForm() {
    const form = document.getElementById("direct");
    if (!form) return;
    form.hidden = false;
    const sido = form.elements.sido;
    const names = document.getElementById("names");
    sido.addEventListener("change", async () => {
      names.replaceChildren();
      const chosen = sido.value;
      try {
        const file = chosen && await records(chosen);
        if (file && sido.value === chosen)
          names.replaceChildren(...[...new Set(file.places.map((p) => p[0]))].map((n) => el("option", { value: n })));
      } catch { /* the names are only a help while typing */ }
    });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const name = form.elements.name.value.trim().slice(0, NAME);
      if (!name) return;
      const msg = form.querySelector(".msg");
      const item = { ...BLANK, id: "", name, sido: sido.value };
      const wanted = norm(name);
      msg.textContent = "공공 기록에서 찾는 중입니다";
      try {
        // a place on the weekly list keeps its own page and its GenRank link
        await placesFile();
        const onList = (n) => Object.keys(places).find((k) => !places[k].typed && places[k].sido === item.sido && norm(places[k].name) === norm(n));
        let id = onList(name);
        if (!id) {
          const file = await records(item.sido);
          if (Object.hasOwn(file.names, wanted)) {
            id = recordId(file, item.sido, wanted);
            if (await typed(id)) id = onList(places[id].name) || id;
          }
        }
        if (id) Object.assign(item, { id, name: places[id].name.slice(0, NAME) });
      } catch {
        msg.textContent = "공공 기록을 불러오지 못했습니다. 잠시 뒤 다시 눌러 주세요";
        return;
      }
      msg.textContent = "";
      if (!find(keyOf(item)) && !put(item)) msg.textContent = `내 여행에는 ${MAX}곳까지 넣을 수 있습니다`;
      else if (document.getElementById("trip")) {
        form.elements.name.value = "";
        form.elements.name.focus();
        document.dispatchEvent(new Event("trip"));
      } else location.href = root + "trip/";
    });
  }

  let listed;
  const placesFile = () => listed ||= fetch(root + "places.json").then((r) => r.json())
    .then((v) => Object.assign(places, v)).catch((err) => { listed = undefined; throw err; });
  // names typed earlier, on this device or in the received link
  const unread = new Set();
  async function typedBefore() {
    let ids = load().map((i) => i.id);
    if (location.hash.startsWith("#t=")) {
      const rows = unpack(location.hash.slice(3));
      ids = ids.concat(Array.isArray(rows) ? rows.slice(0, MAX).map((r) => Array.isArray(r) ? r[0] : "") : []);
    }
    for (const id of new Set(ids)) if (typeof id === "string" && id.startsWith("r:"))
      try { await typed(id); } catch { unread.add(id); }
  }

  async function start() {
    if (blocked) warn();
    directForm();
    const ask = document.getElementById("ask");
    if (ask || document.getElementById("trip")) {
      try { await placesFile(); await typedBefore(); } catch {
        banner("장소 정보를 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요", "broken");
        if (location.hash.startsWith("#t=")) return; // a received list cannot be read without the names
      }
    }
    if (ask && places[ask.dataset.id])
      ask.append(panel({ id: ask.dataset.id, name: places[ask.dataset.id].name, sido: "" }));
    lists();
    trip();
    window.addEventListener("pageshow", (ev) => { if (ev.persisted) lists(); });
  }
  start();
})();
