import { useEffect, useRef, type ClipboardEvent, type KeyboardEvent } from 'react';
import { useLocale } from '../locale';

export const emptyCode = (): string[] => Array<string>(6).fill('');

export function OtpInput({ value, disabled, onChange }: {
  value: string[];
  disabled: boolean;
  onChange: (value: string[]) => void;
}) {
  const t = useLocale();
  const fields = useRef<Array<HTMLInputElement | null>>([]);

  useEffect(() => {
    if (!disabled) fields.current[0]?.focus();
  }, [disabled]);

  function enter(index: number, raw: string) {
    const digits = raw.replace(/[^0-9]/g, '').slice(0, 6);
    if (!digits && raw) return;
    const start = digits.length === 6 ? 0 : index;
    const next = [...value];
    const replacement = digits ? digits.slice(0, next.length - start).split('') : [''];
    next.splice(start, replacement.length, ...replacement);
    onChange(next);
    if (digits) fields.current[Math.min(start + digits.length, next.length - 1)]?.focus();
  }

  function paste(index: number, event: ClipboardEvent<HTMLInputElement>) {
    event.preventDefault();
    const text = event.clipboardData.getData('text');
    if (text) enter(index, text);
  }

  function navigate(index: number, event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      fields.current[index + (event.key === 'ArrowLeft' ? -1 : 1)]?.focus();
      return;
    }
    if (event.key !== 'Backspace' || value[index] || index === 0) return;
    event.preventDefault();
    enter(index - 1, '');
    fields.current[index - 1]?.focus();
  }

  return <fieldset className="otp-row" aria-label={t('Verification code')} dir="ltr">
    {value.map((digit, index) => <input key={index}
      ref={element => { fields.current[index] = element; }}
      aria-label={t('Digit {number} of 6', { number: index + 1 })}
      autoComplete={index === 0 ? 'one-time-code' : 'off'}
      inputMode="numeric" pattern="[0-9]" placeholder="–" required disabled={disabled} value={digit}
      onFocus={event => event.currentTarget.select()} onChange={event => enter(index, event.target.value)}
      onPaste={event => paste(index, event)} onKeyDown={event => navigate(index, event)} />)}
  </fieldset>;
}
