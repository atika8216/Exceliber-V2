interface Props {
  active: boolean;
}

export default function IntelligenceTrace({ active }: Props) {
  if (!active) return null;

  return (
    <div className="fixed top-0 left-[var(--sidebar-width)] right-0 h-[2px] z-40 overflow-hidden"
         style={{ backgroundColor: 'var(--color-surface-high)' }}>
      <div
        className="h-full w-1/3"
        style={{
          background: `linear-gradient(90deg, var(--color-indigo-deep), var(--color-indigo))`,
          animation: 'intelligenceTrace 1.5s ease-in-out infinite',
        }}
      />
    </div>
  );
}
