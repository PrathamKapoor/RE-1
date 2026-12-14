using System;
using System.Collections.Generic;
using UnityEngine;

namespace BlackwoodHouse.Editor
{
    public readonly struct BoxSpec
    {
        public BoxSpec(Vector3 center, Vector3 size)
        {
            Center = center;
            Size = size;
        }

        public Vector3 Center { get; }
        public Vector3 Size { get; }
    }

    public static class ArchitecturalWall
    {
        public static IReadOnlyList<BoxSpec> WithDoorway(
            float length, float height, float thickness, float doorwayWidth, float doorwayHeight)
        {
            if (length <= 0f || height <= 0f || thickness <= 0f)
                throw new ArgumentException("Wall dimensions must be positive.");
            if (doorwayWidth <= 0f || doorwayWidth >= length)
                throw new ArgumentException("Doorway width must be positive and smaller than the wall.");
            if (doorwayHeight <= 0f || doorwayHeight >= height)
                throw new ArgumentException("Doorway height must be positive and smaller than the wall.");

            float pierWidth = (length - doorwayWidth) * 0.5f;
            float pierOffset = doorwayWidth * 0.5f + pierWidth * 0.5f;
            return new[]
            {
                new BoxSpec(new Vector3(-pierOffset, height * 0.5f, 0f), new Vector3(pierWidth, height, thickness)),
                new BoxSpec(new Vector3(pierOffset, height * 0.5f, 0f), new Vector3(pierWidth, height, thickness)),
                new BoxSpec(new Vector3(0f, doorwayHeight + (height - doorwayHeight) * 0.5f, 0f),
                    new Vector3(doorwayWidth, height - doorwayHeight, thickness)),
            };
        }
    }
}
