import { InputHTMLAttributes, TextareaHTMLAttributes, forwardRef } from 'react'
import { cn } from '@/utils/cn'

type BaseInputProps = {
  label?: string
  error?: string
}

type InputProps = BaseInputProps & InputHTMLAttributes<HTMLInputElement> & {
  as?: 'input'
  rows?: never
}

type TextareaProps = BaseInputProps & TextareaHTMLAttributes<HTMLTextAreaElement> & {
  as: 'textarea'
  type?: never
  rows?: number
}

type CombinedInputProps = InputProps | TextareaProps

export const Input = forwardRef<HTMLInputElement | HTMLTextAreaElement, CombinedInputProps>(
  ({ className, label, error, as = 'input', rows, ...props }, ref) => {
    const baseClasses = 'flex w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm ring-offset-white placeholder:text-gray-400 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary-500 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50'
    const inputClasses = 'file:border-0 file:bg-transparent file:text-sm file:font-medium h-10'
    const textareaClasses = 'min-h-[80px]'
    
    return (
      <div className="w-full">
        {label && (
          <label className="block text-sm font-medium text-gray-700 mb-1">
            {label}
          </label>
        )}
        {as === 'textarea' ? (
          <textarea
            rows={rows}
            className={cn(baseClasses, textareaClasses, error && 'border-red-500 focus-visible:ring-red-500', className)}
            ref={ref as React.ForwardedRef<HTMLTextAreaElement>}
            {...(props as TextareaHTMLAttributes<HTMLTextAreaElement>)}
          />
        ) : (
          <input
            className={cn(baseClasses, inputClasses, error && 'border-red-500 focus-visible:ring-red-500', className)}
            ref={ref as React.ForwardedRef<HTMLInputElement>}
            {...(props as InputHTMLAttributes<HTMLInputElement>)}
          />
        )}
        {error && (
          <p className="mt-1 text-sm text-red-600">{error}</p>
        )}
      </div>
    )
  }
)
Input.displayName = 'Input'

