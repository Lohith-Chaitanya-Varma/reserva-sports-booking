export interface SlotResponse {
  start: string;
  end: string;
  start_local: string;
  end_local: string;
  price: string;
  currency: string;
}

export interface AvailabilityResponse {
  facility_timezone: string;
  date: string;
  slots: SlotResponse[];
}
