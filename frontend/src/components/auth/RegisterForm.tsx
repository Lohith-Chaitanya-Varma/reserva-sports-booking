import React, { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { Select } from '@/components/ui/Select';
import { useToast } from '@/components/ui/Toast';
import { sanitizeRedirectPath, useRegister } from '@/hooks/useAuth';
import {
  getUtf8ByteLength,
  MAX_PASSWORD_BYTES,
  registerSchema,
  type RegisterFormValues,
} from '@/schemas/auth.schema';
import { parseApiError } from '@/utils/errorUtils';

const ROLE_OPTIONS = [
  { value: 'customer', label: 'Customer — Discover & book sports venues' },
  { value: 'owner', label: 'Facility Owner — Manage facilities & courts' },
];

export const RegisterForm: React.FC = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const registerMutation = useRegister();
  const [showPassword, setShowPassword] = useState(false);

  const safeRedirect = sanitizeRedirectPath(searchParams.get('redirect'));

  const {
    register,
    handleSubmit,
    watch,
    setError,
    formState: { errors },
  } = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      email: '',
      full_name: '',
      role: 'customer',
      password: '',
      confirmPassword: '',
    },
  });

  const passwordValue = watch('password') ?? '';
  const byteCount = getUtf8ByteLength(passwordValue);

  const onSubmit = async (values: RegisterFormValues) => {
    try {
      await registerMutation.mutateAsync({
        email: values.email,
        full_name: values.full_name,
        password: values.password,
        role: values.role,
      });

      showToast('Account created! Please sign in.', 'success');
      const nextParams = new URLSearchParams({
        registered: '1',
        email: values.email,
      });
      if (safeRedirect) {
        nextParams.set('redirect', safeRedirect);
      }
      navigate(`/login?${nextParams.toString()}`, { replace: true });
    } catch (err) {
      const parsed = parseApiError(err);
      if (parsed.fieldErrors) {
        for (const [field, msg] of Object.entries(parsed.fieldErrors)) {
          if (field === 'email' || field === 'full_name' || field === 'password' || field === 'role') {
            setError(field, { type: 'server', message: msg });
          }
        }
      }
    }
  };

  const apiError = registerMutation.error ? parseApiError(registerMutation.error) : null;

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
      {apiError && (
        <Alert variant="error" title="Registration failed">
          {apiError.message}
        </Alert>
      )}

      <Input
        label="Full name"
        type="text"
        autoComplete="name"
        placeholder="Alex Morgan"
        error={errors.full_name?.message}
        {...register('full_name')}
      />

      <Input
        label="Email address"
        type="email"
        autoComplete="email"
        placeholder="you@example.com"
        error={errors.email?.message}
        {...register('email')}
      />

      <Select
        label="Account type"
        options={ROLE_OPTIONS}
        error={errors.role?.message}
        {...register('role')}
      />

      <div className="relative">
        <Input
          label="Password"
          type={showPassword ? 'text' : 'password'}
          autoComplete="new-password"
          placeholder="8–72 characters"
          className="pr-10"
          error={errors.password?.message}
          helperText={`Length: ${byteCount}/${MAX_PASSWORD_BYTES} UTF-8 bytes`}
          {...register('password')}
        />
        <button
          type="button"
          onClick={() => setShowPassword((prev) => !prev)}
          aria-label={showPassword ? 'Hide password' : 'Show password'}
          className="absolute right-2.5 top-[34px] rounded p-1 text-slate-400 hover:text-slate-600"
        >
          {showPassword ? (
            <EyeOff className="h-4 w-4" aria-hidden="true" />
          ) : (
            <Eye className="h-4 w-4" aria-hidden="true" />
          )}
        </button>
      </div>

      <Input
        label="Confirm password"
        type={showPassword ? 'text' : 'password'}
        autoComplete="new-password"
        placeholder="Re-enter your password"
        error={errors.confirmPassword?.message}
        {...register('confirmPassword')}
      />

      <Button
        type="submit"
        className="w-full"
        isLoading={registerMutation.isPending}
      >
        Create account
      </Button>

      <p className="text-center text-sm text-slate-600">
        Already have an account?{' '}
        <Link
          to={
            safeRedirect
              ? `/login?redirect=${encodeURIComponent(safeRedirect)}`
              : '/login'
          }
          className="font-semibold text-reserva-600 hover:text-reserva-700"
        >
          Sign in
        </Link>
      </p>
    </form>
  );
};
