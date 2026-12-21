import { useState } from "react";
import preview from "../../../.storybook/preview";
import { Burger } from "./Burger";
import { MenuItem } from "./MenuItem";

const meta = preview.meta({ title: "Components/Navigation" });

function BurgerDemo() {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-card bg-surface-inverse p-10">
      <Burger open={open} onClick={() => setOpen(!open)} />
    </div>
  );
}

export const BurgerButton = meta.story({
  name: "Burger",
  render: () => <BurgerDemo />,
});

export const MenuLink = meta.story({
  name: "Menu item",
  render: () => (
    <div className="max-w-lg rounded-card bg-surface-inverse p-5">
      <MenuItem href="#" title="Comprendre les atteintes">
        Qu’entend-on par atteintes aux libertés culturelles ? Comment sont définies ces atteintes ?
      </MenuItem>
    </div>
  ),
});
