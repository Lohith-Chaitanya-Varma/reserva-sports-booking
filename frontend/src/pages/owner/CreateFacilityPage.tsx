import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft } from 'lucide-react';
import { FacilityForm } from '@/components/owner/FacilityForm';
import { Card, CardContent, CardHeader } from '@/components/ui/Card';
import { useToast } from '@/components/ui/Toast';
import { useCreateFacility } from '@/hooks/useOwnerFacilities';
import type { FacilityFormValues } from '@/schemas/facility.schema';

export const CreateFacilityPage: React.FC = () => {
  const navigate = useNavigate();
  const { showToast } = useToast();
  const createMutation = useCreateFacility();

  const handleCreate = async (values: FacilityFormValues) => {
    const created = await createMutation.mutateAsync(values);
    showToast(`Facility "${created.name}" created.`, 'success');
    navigate(`/owner/facilities/${created.id}`);
  };

  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <Link
          to="/owner/facilities"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          Back to My Facilities
        </Link>
        <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
          Create Facility
        </h1>
        <p className="text-sm text-slate-600">
          Register a new sports venue. After creation, you can add courts, weekly operating hours, blackouts, and pricing rules.
        </p>
      </div>

      <Card>
        <CardHeader>
          <h2 className="text-base font-semibold text-slate-900">Venue Profile &amp; Policy</h2>
        </CardHeader>
        <CardContent>
          <FacilityForm
            onSubmit={handleCreate}
            isSubmitting={createMutation.isPending}
            submitError={createMutation.error}
            submitLabel="Create Facility"
            onCancel={() => navigate('/owner/facilities')}
          />
        </CardContent>
      </Card>
    </div>
  );
};
