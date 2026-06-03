package com.example.app;

import com.example.entities.*;
import com.example.foundation.Utils;
import com.example.foundation.NotFoundException;
import com.example.foundation.MarkerAnnotation;
import com.example.foundation.WithStatus;
import static com.example.foundation.Utils.format;

import java.util.List;
import java.util.Map;
import java.util.HashMap;

public class MainApp {

    private Person person;
    private List<Address> addresses;
    private Map<String, Person> personMap;

    public PersonRepository getRepo() {
        return new PersonRepository();
    }

    public void processCyclicA(CyclicA a) {
        CyclicB b = new CyclicB();
        a.method(b);
    }

    @MarkerAnnotation
    public void annotatedMethod() {
    }

    @WithStatus(EnumStatus.ACTIVE)
    public void methodWithStatus() {
    }

    public void riskyMethod() throws NotFoundException {
        if (person == null) {
            throw new NotFoundException("Person not found");
        }
    }

    public void demo() {
        String s = format("  hello  ");

        EnumStatus status = EnumStatus.ACTIVE;
        switch (status) {
            case ACTIVE:
                break;
            case INACTIVE:
                break;
            case PENDING:
                break;
        }

        Address[] addrArray = new Address[10];
        processPeople(null);
    }

    public void processPeople(List<? extends Person> people) {
        for (Person p : people) {
            // ...
        }
    }

    public static class Helper {
        private Address addr;

        public Person getPerson() {
            return new Person();
        }
    }
}