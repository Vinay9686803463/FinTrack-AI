export function noticePath(item) {
  if (['budget', 'goal'].includes(item.entity_type) && item.entity_id) {
    return `/${item.entity_type}s?id=${encodeURIComponent(item.entity_id)}`
  }
  if (['bills', 'subscriptions', 'recurring'].includes(item.entity_type) && item.entity_id) {
    return `/${item.entity_type}?id=${encodeURIComponent(item.entity_id)}`
  }
  return '/notifications'
}
