// Buy button: checks the quantity, then goes to the confirmation page.
// Nothing is bought until the person presses Confirm on that page.
const product = document.querySelector(".product");
const itemId = product.dataset.itemId;
const buyBtn = document.getElementById("buy-btn");
const qtyInput = document.getElementById("qty");
const messageEl = document.getElementById("message");

function showMessage(text) {
  messageEl.textContent = text;
  messageEl.className = "message error";
}

buyBtn.addEventListener("click", () => {
  const quantity = parseInt(qtyInput.value, 10);
  if (!Number.isInteger(quantity) || quantity < 1) {
    showMessage("Enter a quantity of 1 or more.");
    return;
  }
  window.location.href = `/confirm/${itemId}?quantity=${quantity}`;
});
