package ai.storyfork.content.episode.domain

/** Fork 소유자는 운영이 제한한 상속 회차의 원문을 읽을 수 없다. */
internal fun restrictedInherited(inherited: Boolean, restricted: Boolean) = inherited && restricted
