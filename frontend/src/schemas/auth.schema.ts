import { z } from 'zod';

export const MIN_PASSWORD_CHARS = 8;
export const MAX_PASSWORD_CHARS = 72;
export const MAX_PASSWORD_BYTES = 72;

export function getUtf8ByteLength(value: string): number {
  return new TextEncoder().encode(value).length;
}

export const passwordPolicySchema = z
  .string()
  .min(MIN_PASSWORD_CHARS, `Password must be at least ${MIN_PASSWORD_CHARS} characters long.`)
  .max(MAX_PASSWORD_CHARS, `Password cannot exceed ${MAX_PASSWORD_CHARS} characters.`)
  .refine(
    (val) => getUtf8ByteLength(val) <= MAX_PASSWORD_BYTES,
    (val) => ({
      message: `Password cannot exceed ${MAX_PASSWORD_BYTES} UTF-8 bytes (current: ${getUtf8ByteLength(val)} bytes). Multi-byte characters consume 2–4 bytes each.`,
    })
  );

export const loginSchema = z.object({
  email: z.string().trim().email('Please enter a valid email address.'),
  password: passwordPolicySchema,
});

export const registerSchema = z
  .object({
    email: z.string().trim().email('Please enter a valid email address.'),
    full_name: z
      .string()
      .trim()
      .min(1, 'Full name is required.')
      .max(255, 'Full name cannot exceed 255 characters.'),
    role: z.enum(['customer', 'owner'], {
      required_error: 'Please select an account role.',
    }),
    password: passwordPolicySchema,
    confirmPassword: z.string(),
  })
  .refine((data) => data.password === data.confirmPassword, {
    path: ['confirmPassword'],
    message: 'Passwords do not match.',
  });

export type LoginFormValues = z.infer<typeof loginSchema>;
export type RegisterFormValues = z.infer<typeof registerSchema>;
