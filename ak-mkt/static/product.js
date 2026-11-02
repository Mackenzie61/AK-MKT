// Buy button: sends the purchase to Flask and updates the page without a reload.
const product = document.querySelector(".product");
const itemId = product.dataset.itemId;
const buyBtn = document.getElementById("buy-btn");
const qtyInput = document.getElementById("qty");
const stockEl = document.getElementById("stock-count");
const messageEl = document.getElementById("message");

function showMessage(text, ok) {
  messageEl.textContent = text;
  messageEl.className = "message " + (ok ? "success" : "error");
}

function updateStock(newStock) {
  if (newStock === null || newStock === undefined) return;
  stockEl.textContent = newStock;
  buyBtn.disabled = newStock === 0;
}

buyBtn.addEventListener("click", async () => {
  const quantity = parseInt(qtyInput.value, 10);
  if (!Number.isInteger(quantity) || quantity < 1) {
    showMessage("Enter a quantity of 1 or more.", false);
    return;
  }

  buyBtn.disabled = true;
  try {
    const response = await fetch(`/api/buy/${itemId}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ quantity }),
    });
    if (response.status === 401) {
      // Not logged in: go to the login page and come back to this item afterwards.
      window.location.href = `/login?next=${encodeURIComponent(window.location.pathname)}`;
      return;
    }
    const result = await response.json();
    showMessage(result.message, result.ok);
    updateStock(result.stock);
  } catch (err) {
    showMessage("Could not reach the server. Try again.", false);
    buyBtn.disabled = false;
  }
});
