export function noticePath(item) {
  if (['bills', 'subscriptions', 'recurring'].includes(item.entity_type) && item.entity_id) {
    return `/${item.entity_type}?id=${encodeURIComponent(item.entity_id)}`
  }
  return '/notifications'
}
