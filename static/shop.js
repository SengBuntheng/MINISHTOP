const sort = document.querySelector(".sort select");
sort?.addEventListener("change", () => sort.form.requestSubmit());

for (const image of document.querySelectorAll(".photo img")) {
  const showFallback = () => image.hidden = true;
  image.addEventListener("error", showFallback);
  if (image.complete && !image.naturalWidth) showFallback();
}

for (const input of document.querySelectorAll(".quantity")) {
  const control = document.createElement("div");
  control.className = "stepper";
  input.before(control);
  control.append(input);
  for (const direction of [-1, 1]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = direction < 0 ? "−" : "+";
    button.setAttribute("aria-label", direction < 0 ? "Decrease quantity" : "Increase quantity");
    button.addEventListener("click", () => {
      if (direction < 0) input.stepDown();
      else input.stepUp();
    });
    if (direction < 0) control.prepend(button);
    else control.append(button);
  }
}
