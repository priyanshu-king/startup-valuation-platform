import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

function nextPasswordVisibility(visible) {
  return !visible
}

function passwordToggleMeta(visible) {
  return {
    type: visible ? 'text' : 'password',
    label: visible ? 'Hide password' : 'Show password',
    pressed: Boolean(visible),
  }
}

export default function PasswordInput({ id, value, onChange, ...props }) {
  const [visible, setVisible] = useState(false)
  const meta = passwordToggleMeta(visible)

  return (
    <div className="auth-password">
      <input
        id={id}
        type={meta.type}
        value={value}
        onChange={onChange}
        {...props}
      />
      <button
        type="button"
        className="auth-password__toggle"
        aria-label={meta.label}
        aria-pressed={meta.pressed}
        aria-controls={id}
        title={meta.label}
        onClick={() => setVisible(nextPasswordVisibility)}
      >
        {visible ? <EyeOff size={18} aria-hidden="true" /> : <Eye size={18} aria-hidden="true" />}
      </button>
    </div>
  )
}
