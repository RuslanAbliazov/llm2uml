package com.example.entities;

import com.example.foundation.Entity;
import com.example.foundation.Identifiable;
import com.example.foundation.MarkerAnnotation;
import com.example.foundation.NotFoundException;
import com.example.foundation.Utils;
import java.util.List;

@MarkerAnnotation
public class Person extends Entity implements Identifiable {

    private Address address;
    private EnumStatus status;

    public Address getAddress() {
        return address;
    }

    public void setAddress(Address address) {
        this.address = address;
    }

    public void setAddresses(List<Address> addresses) {
        // just for demo
    }

    public void riskyMethod() throws NotFoundException {
        if (address == null) {
            throw new NotFoundException("Address not found");
        }
    }

    public void demo() {
        Address localAddr = new Address();
        List<Address> addrList = null;

        Object obj = localAddr;
        if (obj instanceof Address) {
            Address casted = (Address) obj;
        }

        String formatted = Utils.format("hello");
        String def = Utils.DEFAULT;

        if (status == EnumStatus.ACTIVE) {
            // ...
        }
    }
}