import React, { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Eye, EyeOff } from 'lucide-react';
import { Alert } from '@/components/ui/Alert';
import { Button } from '@/components/ui/Button';
import { Input } from '@/components/ui/Input';
import { useToast } from '@/components/ui/Toast';
import { getDefaultRouteForRole, sanitizeRedirectPath, useLogin } from '@/hooks/useAuth';
import { loginSchema, type LoginFormValues } from '@/schemas/auth.schema';
import { parseApiError } from '@/utils/errorUtils';

export const LoginForm: React.FC = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { showToast } = useToast();
  const loginMutation = useLogin();
  const [showPassword, setShowPassword] = useState(false);

  const prefilledEmail = searchParams.get('email') ?? '';
  const justRegistered = searchParams.get('registered') === '1';
  const safeRedirect = sanitizeRedirectPath(searchParams.get('redirect'));

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      email: prefilledEmail,
      password: '',
    },
  });

  const onSubmit = async (values: LoginFormValues) => {
    try {
      const user = await loginMutation.mutateAsync(values);
      showToast(`Welcome back, ${user.full_name}!`, 'success');
      navigate(safeRedirect ?? getDefaultRouteForRole(user.role), { replace: true });
    } catch {
      // Handled via loginMutation.error
    }
  };

  const apiError = loginMutation.error ? parseApiError(loginMutation.error) : null;

  return (
    <form onSubmit={handleSubmit(onSubmit)} noValidate className="space-y-4">
      {justRegistered && (
        <Alert variant="success" title="Account created">
          Your account is ready. Please sign in to continue.
        </Alert>
      )}

      {apiError && (
        <Alert variant="error" title="Sign in failed">
          {apiError.message}
        </Alert>
      )}

      <Input
        label="Email address"
        type="email"
        autoComplete="email"
        placeholder="you@example.com"
        error={errors.email?.message}
        {...register('email')}
      />

      <div className="relative">
        <Input
          label="Password"
          type={showPassword ? 'text' : 'password'}
          autoComplete="current-password"
          placeholder="••••••••"
          className="pr-10"
          error={errors.password?.message}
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

      <Button
        type="submit"
        className="w-full"
        isLoading={loginMutation.isPending}
      >
        Sign in
      </Button>

      <p className="text-center text-sm text-slate-600">
        Don&apos;t have an account?{' '}
        <Link
          to={
            safeRedirect
              ? `/register?redirect=${encodeURIComponent(safeRedirect)}`
              : '/register'
          }
          className="font-semibold text-reserva-600 hover:text-reserva-700"
        >
          Create one
        </Link>
      </p>
    </form>
  );
};
