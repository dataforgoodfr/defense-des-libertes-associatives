type ToggleProps<T extends string> = {
  options: { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
};

export function Toggle<T extends string>({ options, value, onChange }: ToggleProps<T>) {
  return (
    <div className="flex rounded-full border border-light-lilac bg-white-gray">
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
          className={`flex-1 cursor-pointer rounded-full border px-3 py-2 text-p1 whitespace-nowrap ${option.value === value ? "border-black-mauve text-black-mauve" : "border-transparent text-purple-gray"}`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}
