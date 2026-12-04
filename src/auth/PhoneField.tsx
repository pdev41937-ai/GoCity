import { useId, useRef, useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { AsYouType, getCountries, getCountryCallingCode, parsePhoneNumberFromString, type CountryCode } from 'libphonenumber-js/max';
import { useLocale } from '../locale';

export type PhoneInput = { country: CountryCode; text: string };

const flagUrls = import.meta.glob<string>('/node_modules/country-flag-icons/3x2/*.svg', {
  eager: true, import: 'default', query: '?url&no-inline',
});
const countryNames = new Intl.DisplayNames(['en'], { type: 'region' });
const countries = getCountries().map(code => ({
  code, name: countryNames.of(code) ?? code, callingCode: getCountryCallingCode(code),
})).sort((a, b) => a.name.localeCompare(b.name));

function internationalParts(text: string) {
  const formatter = new AsYouType();
  formatter.input(text);
  return formatter;
}

export function readPhone(value: string, fallback: CountryCode = 'IN'): PhoneInput {
  const text = value.trimStart();
  if (!text.startsWith('+')) return { country: fallback, text };

  const candidate = internationalParts(text);
  const country = candidate.getCountry();
  const phone = candidate.getNumber();
  if (country && phone?.isValid() && /^[+0-9 .()\-]+$/.test(text)) {
    return { country, text: phone.nationalNumber };
  }
  return { country: country ?? fallback, text };
}

export function validMobile({ text, country }: PhoneInput) {
  if (!/^[+0-9 .()\-]+$/.test(text)) return;
  const phone = parsePhoneNumberFromString(text, { defaultCountry: country, extract: false });
  if (!phone?.isValid() || !phone.country || (!text.startsWith('+') && phone.country !== country)) return;
  const type = phone.getType();
  if (type === 'MOBILE' || type === 'FIXED_LINE_OR_MOBILE') return phone;
}

function Flag({ code }: { code: CountryCode }) {
  const url = flagUrls[`/node_modules/country-flag-icons/3x2/${code}.svg`];
  return url
    ? <img className="mobile-flag" src={url} width={24} height={16} alt="" loading="lazy" />
    : <span aria-hidden="true">{code}</span>;
}

export function PhoneField({ value, valid, disabled, onChange }: {
  value: PhoneInput; valid: boolean; disabled: boolean; onChange: (value: PhoneInput) => void;
}) {
  const t = useLocale();
  const id = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState('');
  const international = value.text.startsWith('+') ? internationalParts(value.text) : undefined;
  const selectedCountry = international ? international.getCountry() : value.country;
  const selectedName = selectedCountry && (countryNames.of(selectedCountry) ?? selectedCountry);
  const callingCode = international?.getCallingCode() ?? getCountryCallingCode(value.country);
  const showValidation = Boolean(value.text) && !valid;
  const filter = search.trim().toLowerCase();
  const matches = open ? countries.filter(({ code, name, callingCode }) =>
    name.toLowerCase().includes(filter) || code.toLowerCase() === filter || `+${callingCode}`.includes(filter)) : [];

  function choose(country: CountryCode) {
    onChange({ country, text: international ? international.getNumber()?.nationalNumber ?? '' : value.text });
    setOpen(false);
    input.current?.focus();
  }

  return <div className="mobile-phone-field">
    <label htmlFor={id}>{t('Phone Number')}</label>
    <div className="input-group">
      <div className="mobile-country-picker" onBlur={event => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }} onKeyDown={event => {
        if (event.key === 'Escape' && open) {
          event.preventDefault();
          setOpen(false);
          toggle.current?.focus();
        }
      }}>
        <button ref={toggle} type="button" className="mobile-country" disabled={disabled} aria-expanded={open}
          aria-controls={open ? `${id}-countries` : undefined}
          aria-label={`${t('Country calling code')}: ${selectedName ? `${selectedName}, ` : ''}+${callingCode}`}
          onClick={() => { setSearch(''); setOpen(!open); }}>
          {selectedCountry && <Flag code={selectedCountry} />}
          <span dir="ltr">+{callingCode}</span>
          <ChevronDown size={16} aria-hidden="true" />
        </button>
        {open && <div id={`${id}-countries`} className="mobile-country-menu">
          <input type="search" autoFocus value={search} placeholder={t('Search countries')}
            aria-label={t('Search countries')} onChange={event => setSearch(event.target.value)}
            onKeyDown={event => {
              if (event.key !== 'Enter') return;
              event.preventDefault();
              if (matches[0]) choose(matches[0].code);
            }} />
          <ul aria-label={t('Countries')}>
            {matches.map(({ code, name, callingCode }) => <li key={code}>
              <button type="button" aria-current={value.country === code ? 'true' : undefined} onClick={() => choose(code)}>
                <Flag code={code} /><span>{name}</span><span dir="ltr">+{callingCode}</span>
              </button>
            </li>)}
          </ul>
          {matches.length === 0 && <p role="status">{t('No countries found')}</p>}
        </div>}
      </div>
      <input ref={input} id={id} type="tel" inputMode="tel" autoComplete="tel" required maxLength={32}
        dir="ltr" value={value.text} disabled={disabled} placeholder={t('Enter your phone number')}
        aria-describedby={showValidation ? `${id}-hint` : undefined}
        onChange={event => onChange(readPhone(event.target.value, value.country))} />
    </div>
    {showValidation && <p id={`${id}-hint`} className="mobile-phone-hint">
      {t('Enter a valid mobile number for the selected country.')}
    </p>}
  </div>;
}
