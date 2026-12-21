"""The SVMs of one project, without a `project` option."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator, Mapping
from typing import TYPE_CHECKING, Unpack

from slashinfra._svm import AsyncSvm, Svm

if TYPE_CHECKING:
    from slashinfra._resources._snapshots import Archive
    from slashinfra._resources._svms import AsyncSvms, Svms

    from ._types import SvmCreateFields


class ProjectSvms:
    """The SVMs of one project, without a `project` option.

    Example:
        >>> vm = acme.svms.get_or_create(name="user-ada")
        >>> vm.state
        'running'
    """

    def __init__(self, inner: Svms) -> None:
        self._inner = inner

    def create(
        self,
        *,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[SvmCreateFields],
    ) -> Svm:
        """Create an SVM in the view's project.

        Args:
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image; creates the snapshot first.
            archive: Create from this archive; creates the snapshot first.
            **fields: The create fields, such as `name` or `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> acme.svms.create(name="user-ada").state
            'stopped'
        """
        return self._inner.create(ttl=ttl, profile=profile, image=image, archive=archive, **fields)

    def get_or_create(
        self,
        *,
        name: str,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[SvmCreateFields],  # ty: ignore[invalid-type-form]
    ) -> Svm:
        """Get the SVM with that name in the view's project, or create it.

        Args:
            name: The unique name of the SVM in its project.
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image when no SVM has the name.
            archive: Create from this archive when no SVM has the name.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> acme.svms.get_or_create(name="user-ada", profile="worker").id
            '6f1c0f0e8a'
        """
        return self._inner.get_or_create(
            name=name,
            ttl=ttl,
            profile=profile,
            image=image,
            archive=archive,
            **fields,  # ty: ignore[parameter-already-assigned]
        )

    def get(self, ref: str) -> Svm:
        """Return one SVM of the view's project by id, name or host.

        Args:
            ref: The SVM id, its name in the project, or its host name.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> acme.svms.get("user-ada").id
            '6f1c0f0e8a'
        """
        return self._inner.get(ref)

    def list(
        self,
        *,
        label: Mapping[str, str] | None = None,
        limit: int | None = None,
    ) -> Iterator[Svm]:
        """Iterate the SVMs of the view's project, following every page.

        Args:
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.
            limit: The page size, 1 to 200.

        Yields:
            One handle per SVM, newest first.

        Example:
            >>> [vm.name for vm in acme.svms.list(label={"team": "core"})]
            ['user-ada']
        """
        return self._inner.list(label=label, limit=limit)

    def delete(self, id: str) -> None:
        """Delete one SVM and its disk.

        Args:
            id: The SVM id.

        Example:
            >>> acme.svms.delete("6f1c0f0e8a")
        """
        self._inner.delete(id)


class AsyncProjectSvms:
    """The SVMs of one project, for AsyncProjectClient.

    Example:
        >>> vm = await acme.svms.get_or_create(name="user-ada")
        >>> vm.state
        'running'
    """

    def __init__(self, inner: AsyncSvms) -> None:
        self._inner = inner

    async def create(
        self,
        *,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[SvmCreateFields],
    ) -> AsyncSvm:
        """Create an SVM in the view's project.

        Args:
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image; creates the snapshot first.
            archive: Create from this archive; creates the snapshot first.
            **fields: The create fields, such as `name` or `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> (await acme.svms.create(name="user-ada")).state
            'stopped'
        """
        return await self._inner.create(ttl=ttl, profile=profile, image=image, archive=archive, **fields)

    async def get_or_create(
        self,
        *,
        name: str,
        ttl: float | None = None,
        profile: str | None = None,
        image: str | None = None,
        archive: Archive | None = None,
        **fields: Unpack[SvmCreateFields],  # ty: ignore[invalid-type-form]
    ) -> AsyncSvm:
        """Get the SVM with that name in the view's project, or create it.

        Args:
            name: The unique name of the SVM in its project.
            ttl: The life of the SVM in seconds; rounded up to whole seconds.
            profile: The workload profile to copy, by id or by name; the API's `profile_id`.
            image: Create from this registry image when no SVM has the name.
            archive: Create from this archive when no SVM has the name.
            **fields: The other create fields, such as `memory_mib`.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> (await acme.svms.get_or_create(name="user-ada")).id
            '6f1c0f0e8a'
        """
        return await self._inner.get_or_create(
            name=name,
            ttl=ttl,
            profile=profile,
            image=image,
            archive=archive,
            **fields,  # ty: ignore[parameter-already-assigned]
        )

    async def get(self, ref: str) -> AsyncSvm:
        """Return one SVM of the view's project by id, name or host.

        Args:
            ref: The SVM id, its name in the project, or its host name.

        Returns:
            A handle whose data is the full SVM model.

        Example:
            >>> (await acme.svms.get("user-ada")).id
            '6f1c0f0e8a'
        """
        return await self._inner.get(ref)

    async def list(
        self,
        *,
        label: Mapping[str, str] | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[AsyncSvm]:
        """Iterate the SVMs of the view's project, following every page.

        Args:
            label: Label filters, ANDed; each becomes a `label.<key>=<value>` query.
            limit: The page size, 1 to 200.

        Yields:
            One handle per SVM, newest first.

        Example:
            >>> [vm.name async for vm in acme.svms.list(label={"team": "core"})]
            ['user-ada']
        """
        return self._inner.list(label=label, limit=limit)

    async def delete(self, id: str) -> None:
        """Delete one SVM and its disk.

        Args:
            id: The SVM id.

        Example:
            >>> await acme.svms.delete("6f1c0f0e8a")
        """
        await self._inner.delete(id)
