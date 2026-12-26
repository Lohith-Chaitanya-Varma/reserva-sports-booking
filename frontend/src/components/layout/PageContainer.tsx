import React from 'react';
import { cn } from '@/utils/cn';

export interface PageContainerProps extends React.HTMLAttributes<HTMLDivElement> {
  narrow?: boolean;
}

export const PageContainer: React.FC<PageContainerProps> = ({
  narrow = false,
  className,
  children,
  ...props
}) => {
  return (
    <div
      className={cn(
        'mx-auto w-full px-4 py-8 sm:px-6 lg:px-8',
        narrow ? 'max-w-md' : 'max-w-7xl',
        className
      )}
      {...props}
    >
      {children}
    </div>
  );
};
