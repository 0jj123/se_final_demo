document.querySelectorAll("[data-map-zoom]").forEach(button => {
  button.addEventListener("click", () => {
    // 有裁切外框時放大外框；整張圖跟著外框一起放大，教室位置不會跑掉
    const target = document.getElementById("mapCrop") || document.getElementById("mapCanvas");
    if (target) target.style.width = `${Number(button.dataset.mapZoom) * 100}%`;
    // 分段按鈕標出目前的大小
    document.querySelectorAll("[data-map-zoom]").forEach(b => b.classList.toggle("is-active", b === button));
  });
});

const positionForm = document.getElementById("positionForm");
if (positionForm) {
  const canvas = document.getElementById("mapCanvas");
  const boxEl = document.getElementById("positionBox");
  const xInput = document.getElementById("mapX");
  const yInput = document.getElementById("mapY");
  const wInput = document.getElementById("mapW");
  const hInput = document.getElementById("mapH");
  const defaultW = Number(positionForm.dataset.defaultW);
  const defaultH = Number(positionForm.dataset.defaultH);
  const saveButton = document.getElementById("savePosition");
  const clearButton = document.getElementById("clearPosition");
  const message = document.getElementById("positionMessage");
  const roomId = Number(positionForm.dataset.roomId);
  const floor = Number(positionForm.dataset.floor);
  const token = positionForm.elements.namedItem("token").value;

  const inputs = [xInput, yInput, wInput, hInput];
  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  // 依欄位的中心點與寬高畫出預覽框（跟公開平面圖的框長得一樣）
  function refreshPin() {
    const valid = inputs.every(input => input.value !== "" && input.checkValidity());
    saveButton.disabled = !valid;
    boxEl.hidden = !valid;
    if (!valid) return;
    const w = Number(wInput.value), h = Number(hInput.value);
    const left = clamp(Number(xInput.value) - w / 2, 0, 100 - w);
    const top = clamp(Number(yInput.value) - h / 2, 0, 100 - h);
    Object.assign(boxEl.style, { left: `${left}%`, top: `${top}%`, width: `${w}%`, height: `${h}%` });
  }

  function setBox(x1, y1, x2, y2) {
    xInput.value = ((x1 + x2) / 2).toFixed(2);
    yInput.value = ((y1 + y2) / 2).toFixed(2);
    wInput.value = Math.max(Math.abs(x2 - x1), 0.5).toFixed(2);
    hInput.value = Math.max(Math.abs(y2 - y1), 0.5).toFixed(2);
    refreshPin();
  }

  function pointOf(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: clamp((event.clientX - rect.left) / rect.width * 100, 0, 100),
      y: clamp((event.clientY - rect.top) / rect.height * 100, 0, 100),
    };
  }

  // 按住拖曳畫框；只點一下（幾乎沒移動）就用預設大小、以點的位置為中心
  let start = null;
  canvas.addEventListener("pointerdown", event => {
    if (event.button !== 0) return;
    event.preventDefault();
    start = pointOf(event);
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => {
    if (!start) return;
    const p = pointOf(event);
    if (Math.abs(p.x - start.x) > 0.3 || Math.abs(p.y - start.y) > 0.3) setBox(start.x, start.y, p.x, p.y);
  });
  canvas.addEventListener("pointerup", event => {
    if (!start) return;
    const p = pointOf(event);
    if (Math.abs(p.x - start.x) < 0.5 && Math.abs(p.y - start.y) < 0.5) {
      setBox(p.x - defaultW / 2, p.y - defaultH / 2, p.x + defaultW / 2, p.y + defaultH / 2);
      message.textContent = "已用預設大小框住，按儲存後才會更新公開平面圖。也可以按住拖曳框出實際範圍。";
    } else {
      setBox(start.x, start.y, p.x, p.y);
      message.textContent = "已框出教室範圍，按儲存後才會更新公開平面圖。";
    }
    start = null;
  });
  inputs.forEach(input => input.addEventListener("input", refreshPin));
  refreshPin();

  async function sendPosition(url, data) {
    saveButton.disabled = true;
    clearButton.disabled = true;
    message.textContent = "儲存中……";
    try {
      const response = await fetch(url, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data)
      });
      const result = await response.json();
      if (!response.ok) {
        message.textContent = typeof result.detail === "string" ? result.detail : "位置格式不正確，請確認座標在0～100之間。";
        return;
      }
      window.location.href = `/space/map?floor=${floor}&room=${roomId}`;
    } catch (error) {
      message.textContent = "無法確認儲存結果，請先查看平面圖再重試。";
    } finally {
      clearButton.disabled = false;
      refreshPin();
    }
  }

  positionForm.addEventListener("submit", event => {
    event.preventDefault();
    if (!positionForm.reportValidity()) return;
    sendPosition(`/space/admin/rooms/${roomId}/position`, {
      x: Number(xInput.value), y: Number(yInput.value),
      w: Number(wInput.value), h: Number(hInput.value), floor, token
    });
  });
  clearButton.addEventListener("click", () => {
    sendPosition(`/space/admin/rooms/${roomId}/position/clear`, { token });
  });
}
