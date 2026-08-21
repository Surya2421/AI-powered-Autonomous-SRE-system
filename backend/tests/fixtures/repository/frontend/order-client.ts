export interface OrderResponse {
  orderId: string;
  status: string;
}

export async function fetchOrder(orderId: string): Promise<OrderResponse> {
  const response = await fetch(`/api/orders/${orderId}`);
  if (!response.ok) throw new Error("OrderApiError");
  return response.json() as Promise<OrderResponse>;
}
