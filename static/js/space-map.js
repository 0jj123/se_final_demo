document.querySelectorAll("[data-map-zoom]").forEach(button => {
  button.addEventListener("click", () => {
    const canvas = document.getElementById("mapCanvas");
    if (canvas) canvas.style.width = `${Number(button.dataset.mapZoom) * 100}%`;
  });
});

const positionForm = document.getElementById("positionForm");
if (positionForm) {
  const canvas = document.getElementById("mapCanvas");
  const pin = document.getElementById("positionPin");
  const xInput = document.getElementById("mapX");
  const yInput = document.getElementById("mapY");
  const saveButton = document.getElementById("savePosition");
  const clearButton = document.getElementById("clearPosition");
  const message = document.getElementById("positionMessage");
  const roomId = Number(positionForm.dataset.roomId);
  const floor = Number(positionForm.dataset.floor);
  const token = positionForm.elements.namedItem("token").value;

  function refreshPin() {
    const valid = xInput.value !== "" && yInput.value !== ""
      && xInput.checkValidity() && yInput.checkValidity();
    saveButton.disabled = !valid;
    pin.hidden = !valid;
    if (valid) {
      pin.style.left = `${Number(xInput.value)}%`;
      pin.style.top = `${Number(yInput.value)}%`;
    }
  }

  canvas.addEventListener("click", event => {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const x = Math.max(0, Math.min(100, (event.clientX - rect.left) / rect.width * 100));
    const y = Math.max(0, Math.min(100, (event.clientY - rect.top) / rect.height * 100));
    xInput.value = x.toFixed(2);
    yInput.value = y.toFixed(2);
    refreshPin();
    message.textContent = "已選取位置，按儲存後才會更新公開平面圖。";
  });
  xInput.addEventListener("input", refreshPin);
  yInput.addEventListener("input", refreshPin);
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
      x: Number(xInput.value), y: Number(yInput.value), floor, token
    });
  });
  clearButton.addEventListener("click", () => {
    sendPosition(`/space/admin/rooms/${roomId}/position/clear`, { token });
  });
}
